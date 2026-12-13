#!/usr/bin/env python3
"""Legacy whole-file apply vs streaming apply, both using B's REAL _apply.

Each scenario/variant runs in its own subprocess against its own copy of the
synthetic log, sqlite replica DB, mind-state and follower-state. Peak RSS is
ru_maxrss of the child.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import resource
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLLOWERS = HERE.parent
sys.path.insert(0, str(FOLLOWERS))
sys.path.insert(0, str(FOLLOWERS / "source-b"))
sys.path.insert(0, str(HERE))

import synth_real  # noqa: E402


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def bind(mod, work: Path) -> None:
    mod.ROOT = work
    mod.LOG = work / "follower-log.jsonl"
    mod.STATE = work / "follower-state.json"
    mod.MIND_STATE = work / "mind-state.json"
    mod.DB = work / "replica" / "tasks.db"


def peak_mib() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


class Crash(BaseException):
    """Simulated process kill (not caught by follower's `except Exception`)."""


def child(args) -> dict:
    work = Path(args.work)
    save_calls = {"n": 0}
    if args.variant == "legacy":
        mod = load_module("legacy_follower", FOLLOWERS / "source-b" / "follower.py")
        apply_local = lambda st: mod._apply_local_committed(st)
        orig_save = mod._save_state

        def counted_save(st, _o=orig_save):
            save_calls["n"] += 1
            _o(st)

        mod._save_state = counted_save
    else:
        mod = load_module("streaming_follower", FOLLOWERS / "follower_streaming.py")
        mod._STREAMING_APPLIER = None
        os.environ["SMMB_FOLLOWER_CKPT_ENTRIES"] = str(args.ckpt_entries)
        os.environ["SMMB_FOLLOWER_CKPT_SECONDS"] = "1e9"
        apply_local = lambda st: mod._apply_local_committed(st)
    bind(mod, work)

    real_apply = mod._apply
    calls = {"n": 0}
    crash_after = args.crash_after

    def counting_apply(entry, commit_index, proof):
        real_apply(entry, commit_index, proof)
        calls["n"] += 1
        if crash_after and calls["n"] >= crash_after:
            raise Crash()

    mod._apply = counting_apply
    if args.variant == "streaming":
        orig_ss = mod._save_state

        def counted_ss(st, _o=orig_ss):
            save_calls["n"] += 1
            _o(st)

        mod._save_state = counted_ss
        mod._STREAMING_APPLIER = None

    state = mod._load_state()
    base = peak_mib()
    t0 = time.perf_counter()
    crashed = False
    steady = None
    try:
        apply_local(state)
        if args.steady_polls:
            # Simulate later poll rounds with nothing new (B calls this every ~1 s).
            t1 = time.perf_counter()
            for _ in range(args.steady_polls):
                apply_local(state)
            steady = round((time.perf_counter() - t1) / args.steady_polls, 3)
    except Crash:
        crashed = True
    dt = time.perf_counter() - t0
    return {"variant": args.variant, "crashed": crashed, "apply_calls": calls["n"],
            "seconds": round(dt, 2), "peak_rss_mib": round(peak_mib(), 1),
            "baseline_rss_mib": round(base, 1),
            "applied_index_in_memory": state.get("applied_index"),
            "steady_poll_seconds_avg": steady,
            "state_save_calls": save_calls["n"]}


def sha(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def logical_db(path: Path) -> dict:
    conn = sqlite3.connect(path)
    out = {}
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    for t in tables:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
        rows = conn.execute(f"SELECT * FROM {t}").fetchall()
        out[t] = {"cols": cols, "rows": sorted(rows, key=lambda r: json.dumps(r, default=str))}
    conn.close()
    return out


def compare(a: Path, b: Path) -> dict:
    res = {}
    for name in ("replica/tasks.db", "mind-state.json"):
        pa, pb = a / name, b / name
        res[name] = {"legacy_sha256": sha(pa), "streaming_sha256": sha(pb),
                     "byte_identical": sha(pa) == sha(pb) and sha(pa) is not None}
    la, lb = logical_db(a / "replica" / "tasks.db"), logical_db(b / "replica" / "tasks.db")
    res["db_logical_identical"] = la == lb
    diffs = {}
    for t in sorted(set(la) | set(lb)):
        if la.get(t) != lb.get(t):
            if t == "task_commands":
                cols = la[t]["cols"]
                ci, si = cols.index("command_id"), cols.index("seq")
                ma = {r[ci]: r for r in la[t]["rows"]}
                mb = {r[ci]: r for r in lb[t]["rows"]}
                seq_diff = [k for k in ma if k in mb and ma[k][si] != mb[k][si]]
                non_seq = []
                for k in set(ma) | set(mb):
                    ra, rb = ma.get(k), mb.get(k)
                    if ra is None or rb is None:
                        non_seq.append(k)
                        continue
                    if tuple(x for j, x in enumerate(ra) if j != si) != tuple(x for j, x in enumerate(rb) if j != si):
                        non_seq.append(k)
                diffs[t] = {"rows_legacy": len(la[t]["rows"]), "rows_streaming": len(lb[t]["rows"]),
                            "seq_differs": len(seq_diff), "non_seq_differs": len(non_seq),
                            "sample_seq": [(k, ma[k][si], mb[k][si]) for k in sorted(seq_diff)[:3]]}
            else:
                diffs[t] = {"legacy": la.get(t), "streaming": lb.get(t)}
    res["db_diffs"] = diffs
    # logical equality ignoring seq
    res["db_logical_identical_ignoring_seq"] = (
        all(d.get("non_seq_differs", 1) == 0 for t, d in diffs.items() if t == "task_commands")
        and all(t in ("task_commands", "sqlite_sequence") for t in diffs)
    )
    ma = json.loads((a / "mind-state.json").read_text()) if (a / "mind-state.json").exists() else None
    mb = json.loads((b / "mind-state.json").read_text()) if (b / "mind-state.json").exists() else None
    res["mind_state_semantic_identical"] = ma == mb
    sa = json.loads((a / "follower-state.json").read_text())
    sb = json.loads((b / "follower-state.json").read_text())
    res["applied_index"] = {"legacy": sa.get("applied_index"), "streaming": sb.get("applied_index")}
    res["streaming_cursor_present"] = "apply_cursor" in sb
    return res


def prepare(work: Path, log_src: Path, proofs: dict, n: int) -> None:
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    shutil.copyfile(log_src, work / "follower-log.jsonl")
    synth_real.init_db(work / "replica" / "tasks.db")
    (work / "follower-state.json").write_text(json.dumps({
        "term": 1, "last_index": n, "commit_index": n, "applied_index": 0,
        "commit_proofs": proofs}))


def run_child(variant, work, crash_after=0, ckpt_entries=500, steady_polls=0):
    out = subprocess.run(
        [sys.executable, __file__, "--child", "--variant", variant, "--work", str(work),
         "--crash-after", str(crash_after), "--ckpt-entries", str(ckpt_entries),
         "--steady-polls", str(steady_polls)],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-3000:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--variant", default="legacy")
    ap.add_argument("--work")
    ap.add_argument("--crash-after", type=int, default=0)
    ap.add_argument("--ckpt-entries", type=int, default=500)
    ap.add_argument("--lines", type=int, default=20000)
    ap.add_argument("--small-lines", type=int, default=3000)
    ap.add_argument("--crash-at", type=int, default=2350)
    ap.add_argument("--steady-polls", type=int, default=0)
    ap.add_argument("--skip-crash", action="store_true")
    ap.add_argument("--datadir", type=Path, default=HERE / "_data")
    args = ap.parse_args()
    if args.child:
        print(json.dumps(child(args)))
        return

    dd = args.datadir
    dd.mkdir(parents=True, exist_ok=True)
    report = {"scenarios": {}}

    # ---- Scenario A: big log, clean run, real apply, memory ----
    big_log = dd / "big-log.jsonl"
    entries, proofs = synth_real.build(args.lines, pad=True)
    synth_real.write_log(big_log, entries)
    runs = {}
    for v in ("legacy", "streaming"):
        w = dd / f"A-{v}"
        prepare(w, big_log, proofs, args.lines)
        runs[v] = run_child(v, w, steady_polls=args.steady_polls)
    report["scenarios"]["A_clean_big_real_apply"] = {
        "log_bytes": big_log.stat().st_size, "log_lines": args.lines,
        "runs": runs, "compare": compare(dd / "A-legacy", dd / "A-streaming")}

    if args.skip_crash:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
        return

    # ---- Scenario B: crash between checkpoints, restart, then compare ----
    small_log = dd / "small-log.jsonl"
    entries_s, proofs_s = synth_real.build(args.small_lines, pad=False)
    synth_real.write_log(small_log, entries_s)
    runs = {}
    wl = dd / "B-legacy"
    prepare(wl, small_log, proofs_s, args.small_lines)
    runs["legacy_clean"] = run_child("legacy", wl)
    ws = dd / "B-streaming"
    prepare(ws, small_log, proofs_s, args.small_lines)
    runs["streaming_crash"] = run_child("streaming", ws, crash_after=args.crash_at,
                                        ckpt_entries=args.ckpt_entries)
    st = json.loads((ws / "follower-state.json").read_text())
    runs["streaming_on_disk_after_crash"] = {
        "applied_index": st.get("applied_index"),
        "cursor_offset": (st.get("apply_cursor") or {}).get("offset")}
    runs["streaming_restart"] = run_child("streaming", ws, ckpt_entries=args.ckpt_entries)
    report["scenarios"]["B_streaming_crash_then_restart"] = {
        "log_lines": args.small_lines, "crash_after_apply_calls": args.crash_at,
        "ckpt_entries": args.ckpt_entries,
        "runs": runs, "compare": compare(wl, ws)}

    # ---- Scenario C: legacy crash between apply and its per-entry save ----
    wlc = dd / "C-legacy-crash"
    prepare(wlc, small_log, proofs_s, args.small_lines)
    runs = {"legacy_crash": run_child("legacy", wlc, crash_after=args.crash_at)}
    st = json.loads((wlc / "follower-state.json").read_text())
    runs["legacy_on_disk_after_crash"] = {"applied_index": st.get("applied_index")}
    runs["legacy_restart"] = run_child("legacy", wlc)
    report["scenarios"]["C_legacy_crash_then_restart"] = {
        "runs": runs, "compare_vs_legacy_clean": compare(wl, wlc)}

    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
