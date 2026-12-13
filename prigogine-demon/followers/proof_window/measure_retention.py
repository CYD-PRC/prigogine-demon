#!/usr/bin/env python3
"""State size and save-time cost of commit_proofs before/after retention trim."""
from __future__ import annotations

import json
import os
import resource
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "source-b"))
from proof_retention import trim_commit_proofs  # noqa: E402

legacy = None


def load_legacy():
    import importlib.util
    spec = importlib.util.spec_from_file_location("legacy_follower", HERE.parent / "source-b" / "follower.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def make_state(n: int, applied: int) -> dict:
    proofs = {str(i): {"entry_index": i, "entry_hash": f"{i:064x}",
                       "quorum": ["server-a-01", "server-b-01"]} for i in range(1, n + 1)}
    return {"term": 1, "last_index": n, "commit_index": n, "applied_index": applied,
            "last_hash": "f" * 64, "commit_proofs": proofs}


def bench_save(mod, state: dict, repeats: int) -> dict:
    t_d = []
    for _ in range(repeats):
        t = time.perf_counter()
        json.dumps(state, ensure_ascii=False, sort_keys=True)
        t_d.append(time.perf_counter() - t)
    t_s = []
    for _ in range(repeats):
        t = time.perf_counter()
        mod._save_state(state)
        t_s.append(time.perf_counter() - t)
    size = mod.STATE.stat().st_size
    return {"state_file_bytes": size,
            "json_dumps_ms_avg": round(1000 * sum(t_d) / repeats, 2),
            "save_state_ms_avg": round(1000 * sum(t_s) / repeats, 2),
            "proofs": len(state.get("commit_proofs") or {})}


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 76925
    applied = n
    mod = load_legacy()
    out = {"entries": n, "applied_index": applied, "variants": {}}
    with tempfile.TemporaryDirectory() as tmp:
        mod.ROOT = Path(tmp)
        mod.STATE = Path(tmp) / "follower-state.json"
        for label, w in (("no_trim", None), ("W1000", 1000), ("W2000", 2000)):
            st = make_state(n, applied)
            if w is not None:
                trim_commit_proofs(st, w)
            rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
            r = bench_save(mod, st, 20)
            r["peak_rss_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
            out["variants"][label] = r
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
