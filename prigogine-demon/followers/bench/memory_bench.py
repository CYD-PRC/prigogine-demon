#!/usr/bin/env python3
"""Compare legacy whole-file _apply_local_committed vs streaming applier.

Each variant runs in its own subprocess; peak RSS is ru_maxrss of that child.
Synthetic log sized like B (335 MB / ~76.9k lines). Apply callback is a
counter (no sqlite / mind writes) so the comparison isolates log reading.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLLOWERS = HERE.parent
sys.path.insert(0, str(FOLLOWERS))
sys.path.insert(0, str(FOLLOWERS / "tests"))
sys.path.insert(0, str(FOLLOWERS / "source-b"))

from streaming_apply import StreamingCommittedApplier, atomic_save_json  # noqa: E402
from synth import write_log  # noqa: E402


def peak_mib() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def child(variant: str, log: Path, state_path: Path, commit: int, applied: int) -> dict:
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state.setdefault("commit_index", commit)
    state.setdefault("applied_index", applied)
    state["commit_index"] = commit
    counter = {"n": 0}

    def apply_fn(entry, commit_index, proof):
        counter["n"] += 1

    saves = {"n": 0}

    def save(s):
        saves["n"] += 1
        atomic_save_json(state_path, s)

    base = peak_mib()
    t0 = time.perf_counter()
    extra = {}
    if variant == "legacy":
        spec = importlib.util.spec_from_file_location("legacy", FOLLOWERS / "source-b" / "follower.py")
        legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(legacy)
        legacy.LOG = log
        legacy.STATE = state_path
        legacy.ROOT = state_path.parent
        legacy._apply = apply_fn
        legacy._save_state = save
        legacy._apply_local_committed(state)
    else:
        applier = StreamingCommittedApplier(log, apply_fn, save,
                                            save_every_applied=500, save_every_seconds=2.0)
        st = applier(state)
        extra = {"lines_read": st.lines_read, "bytes_read": st.bytes_read,
                 "fast_path": st.fast_path, "start_offset": st.start_offset}
    dt = time.perf_counter() - t0
    return {"variant": variant, "peak_rss_mib": round(peak_mib(), 1),
            "baseline_rss_mib": round(base, 1), "seconds": round(dt, 2),
            "applied": counter["n"], "state_saves": saves["n"],
            "applied_index": state.get("applied_index"), **extra}


def run_child(variant, log, state_path, commit, applied):
    out = subprocess.run(
        [sys.executable, __file__, "--child", variant, "--log", str(log),
         "--state", str(state_path), "--commit", str(commit), "--applied", str(applied)],
        capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--child")
    ap.add_argument("--log", type=Path)
    ap.add_argument("--state", type=Path)
    ap.add_argument("--commit", type=int, default=0)
    ap.add_argument("--applied", type=int, default=0)
    ap.add_argument("--lines", type=int, default=76925)
    ap.add_argument("--workdir", type=Path, default=HERE / "_data")
    args = ap.parse_args()
    if args.child:
        print(json.dumps(child(args.child, args.log, args.state, args.commit, args.applied)))
        return

    args.workdir.mkdir(parents=True, exist_ok=True)
    log = args.workdir / "follower-log.jsonl"
    if not log.exists():
        write_log(log, args.lines)
    n_lines = sum(1 for _ in open(log, "rb"))
    results = {"log_bytes": log.stat().st_size, "log_lines": n_lines, "runs": []}

    # Scenario 1: cold start, applied_index=0, all committed (worst case: apply everything)
    for variant in ("legacy", "streaming"):
        sp = args.workdir / f"state-{variant}-cold.json"
        if sp.exists():
            sp.unlink()
        results["runs"].append({"scenario": "cold_start_apply_all",
                                **run_child(variant, log, sp, n_lines, 0)})

    # Scenario 2: steady state, already applied everything (what B does every poll)
    for variant in ("legacy", "streaming"):
        sp = args.workdir / f"state-{variant}-steady.json"
        if sp.exists():
            sp.unlink()
        run_child(variant, log, sp, n_lines, 0)  # warm up state/cursor
        results["runs"].append({"scenario": "steady_state_poll_nothing_new",
                                **run_child(variant, log, sp, n_lines, 0)})
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
