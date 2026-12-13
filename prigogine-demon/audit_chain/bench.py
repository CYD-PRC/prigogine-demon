#!/usr/bin/env python3
"""Compare legacy whole-chain load vs streaming checkpoint verifier (subprocess peak RSS)."""
from __future__ import annotations

import json
import resource
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def child(mode: str, root: Path) -> dict:
    base = root / "events.json"
    seg = root / "audit-segments"
    ck = root / f"ckpt-{mode}.json"
    b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    t = time.perf_counter()
    if mode == "legacy":
        from legacy_load import legacy_load
        log = legacy_load(base, seg)
        n = len(log)
        extra = {}
    else:
        from streaming_chain import ChainVerifier
        r = ChainVerifier(base, seg, ck).verify()
        n = r.total_verified
        extra = {"ok": r.ok, "this_run": r.events_verified_this_run,
                 "from_checkpoint": r.started_from_checkpoint,
                 "legacy_exemptions": r.legacy_exemptions}
    dt = time.perf_counter() - t
    return {"mode": mode, "events": n, "seconds": round(dt, 2),
            "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "baseline_rss_mib": round(b, 1), **extra}


def run(mode, root):
    out = subprocess.run([sys.executable, __file__, "--child", mode, str(root)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        print(json.dumps(child(sys.argv[2], Path(sys.argv[3]))))
        return
    root = Path(sys.argv[1])
    res = []
    res.append({"scenario": "cold_start", **run("legacy", root)})
    res.append({"scenario": "cold_start", **run("streaming", root)})
    res.append({"scenario": "restart_no_new_events", **run("streaming", root)})
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
