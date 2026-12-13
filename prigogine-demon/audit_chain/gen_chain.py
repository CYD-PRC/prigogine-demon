#!/usr/bin/env python3
"""Generate a synthetic hash-chained audit: base events.json (JSON array) + segments jsonl."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from streaming_chain import GENESIS, _canonical_event_hash  # noqa: E402

PAD = "x" * 150


def make_event(i: int, prev: str, legacy_termination: bool = False) -> dict:
    e = {
        "event_id": i,
        "timestamp": 1765000000.0 + i,
        "event_type": "TOOL_CALL" if i % 7 else "GEAR_SWITCH",
        "actor": "runtime",
        "prev_hash": prev,
        "details": {"pad": PAD, "n": i},
    }
    if e["event_type"] == "GEAR_SWITCH":
        e["new_gear"] = 3 if i % 2 else 2
    if legacy_termination:
        # historical shape: hash computed BEFORE termination_reason was added
        e["event_type"] = "CIRCUIT_BREAKER"
        e.pop("new_gear", None)
        e["actor"] = "autogpt"
        e["hash"] = _canonical_event_hash(e)
        e["termination_reason"] = "circuit_breaker"
        return e
    e["hash"] = _canonical_event_hash(e)
    return e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--base-events", type=int, default=300000)
    ap.add_argument("--segment-events", type=int, default=150000)
    ap.add_argument("--segments", type=int, default=24)
    ap.add_argument("--legacy-at", type=int, default=0, help="event_id to write in legacy termination shape")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    seg_dir = a.out / "audit-segments"
    seg_dir.mkdir(exist_ok=True)
    prev = GENESIS
    i = 0
    with open(a.out / "events.json", "w", encoding="utf-8") as fh:
        fh.write('{"events": [')
        for k in range(a.base_events):
            i += 1
            e = make_event(i, prev, legacy_termination=(i == a.legacy_at))
            prev = e["hash"]
            if k:
                fh.write(", ")
            fh.write(json.dumps(e, ensure_ascii=False))
        fh.write('], "current_gear": 3, "gear_source": "api"}')
    per = max(1, a.segment_events // a.segments)
    written = 0
    for s in range(1, a.segments + 1):
        with open(seg_dir / f"segment-{s:06d}.jsonl", "w", encoding="utf-8") as fh:
            n = per if s < a.segments else a.segment_events - written
            for _ in range(n):
                i += 1
                e = make_event(i, prev, legacy_termination=(i == a.legacy_at))
                prev = e["hash"]
                fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True, default=str) + "\n")
            written += n
    print(json.dumps({"events": i}))


if __name__ == "__main__":
    main()
