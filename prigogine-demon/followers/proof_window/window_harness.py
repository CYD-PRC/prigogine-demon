#!/usr/bin/env python3
"""Crash/restart harness for commit_proofs retention window (streaming follower, real _apply)."""
from __future__ import annotations

import argparse
import json
import os
import resource
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLLOWERS = HERE.parent
sys.path.insert(0, str(FOLLOWERS))
sys.path.insert(0, str(FOLLOWERS / "source-b"))
sys.path.insert(0, str(FOLLOWERS / "real_apply"))
sys.path.insert(0, str(HERE))

import compare_real_apply as cmp  # noqa: E402
import synth_real  # noqa: E402
from proof_retention import retained_save  # noqa: E402


class Crash(BaseException):
    pass


def child(a) -> dict:
    work = Path(a.work)
    mod = cmp.load_module("streaming_follower", FOLLOWERS / "follower_streaming.py")
    cmp.bind(mod, work)
    os.environ["SMMB_FOLLOWER_CKPT_ENTRIES"] = str(a.ckpt_entries)
    os.environ["SMMB_FOLLOWER_CKPT_SECONDS"] = "1e9"

    saves = {"n": 0}
    base_save = mod._save_state

    def counted(st):
        saves["n"] += 1
        base_save(st)

    mod._save_state = retained_save(counted, a.window) if a.window >= 0 else counted

    real_apply = mod._apply
    calls = {"n": 0}

    def crashing_apply(entry, commit_index, proof):
        real_apply(entry, commit_index, proof)
        calls["n"] += 1
        if a.crash_after and calls["n"] >= a.crash_after:
            raise Crash()

    mod._apply = crashing_apply
    mod._STREAMING_APPLIER = None

    state = mod._load_state()
    leader_proofs = {}
    if a.leader_resend:
        leader_proofs = json.loads(Path(a.leader_resend).read_text())

    result = {"window": a.window}
    crashed = False
    error = None
    for poll in range(a.polls):
        # Simulate the main loop merging leader-sent proofs before applying.
        if leader_proofs:
            state.setdefault("commit_proofs", {}).update(leader_proofs)
        try:
            mod._apply_local_committed(state)
        except Crash:
            crashed = True
            break
        except Exception as exc:  # follower main records and continues; we record
            error = f"{type(exc).__name__}: {exc}"
            state["last_error"] = error
            break
    disk = json.loads((work / "follower-state.json").read_text()) if (work / "follower-state.json").exists() else {}
    result.update({
        "crashed": crashed,
        "error": error,
        "apply_calls": calls["n"],
        "state_saves": saves["n"],
        "applied_index_in_memory": state.get("applied_index"),
        "applied_index_on_disk": disk.get("applied_index"),
        "proofs_in_memory": len(state.get("commit_proofs") or {}),
        "proofs_on_disk": len(disk.get("commit_proofs") or {}),
        "state_file_bytes": (work / "follower-state.json").stat().st_size if (work / "follower-state.json").exists() else 0,
        "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    })
    return result


def run(variant_args: list[str]) -> dict:
    import subprocess
    out = subprocess.run([sys.executable, __file__, "--child", *variant_args],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-3000:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--work")
    ap.add_argument("--window", type=int, default=0)
    ap.add_argument("--crash-after", type=int, default=0)
    ap.add_argument("--ckpt-entries", type=int, default=500)
    ap.add_argument("--polls", type=int, default=1)
    ap.add_argument("--leader-resend")
    a = ap.parse_args()
    if a.child:
        print(json.dumps(child(a)))


if __name__ == "__main__":
    main()
