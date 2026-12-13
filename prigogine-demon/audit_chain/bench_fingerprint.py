#!/usr/bin/env python3
"""Checkpoint size and resume cost: old edges fingerprint vs fixed-size block hashes."""
from __future__ import annotations

import json
import resource
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def child(scheme: str, ckpt: str, root: Path, block: int) -> dict:
    from streaming_chain import ChainVerifier
    v = ChainVerifier(root / "events.json", root / "audit-segments", ckpt,
                      fingerprint=scheme, block_size=block)
    b = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    t = time.perf_counter()
    r = v.verify()
    dt = time.perf_counter() - t
    return {"scheme": scheme, "block_size": block, "seconds": round(dt, 3),
            "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "from_checkpoint": r.started_from_checkpoint, "reset": r.checkpoint_reset,
            "this_run": r.events_verified_this_run, "ok": r.ok,
            "ckpt_bytes": Path(ckpt).stat().st_size}


def run(*args) -> dict:
    out = subprocess.run([sys.executable, __file__, "--child", *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def main():
    if sys.argv[1] == "--child":
        print(json.dumps(child(sys.argv[2], sys.argv[3], Path(sys.argv[4]), int(sys.argv[5]))))
        return
    root = Path(sys.argv[1])
    work = Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    res = []
    for scheme, block in (("edges", 1 << 20), ("blocks", 1 << 20), ("blocks", 4 << 20), ("blocks", 256 << 10)):
        ck = work / f"ckpt-{scheme}-{block}.json"
        if ck.exists():
            ck.unlink()
        cold = run(scheme, str(ck), str(root), str(block))
        warm = run(scheme, str(ck), str(root), str(block))
        res.append({"scheme": scheme, "block_kib": block >> 10, "cold": cold, "resume_no_new": warm})
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
