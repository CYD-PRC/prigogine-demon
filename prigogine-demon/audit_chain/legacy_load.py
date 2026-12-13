"""Model of A's startup load: json.load whole base + read all segments into one list.

Mirrors audit/state_machine.py _read_base_cached (json.load) and
_read_segment_events (accumulate every segment's events in memory), and
_load_events (event_log = base events + segment events). Read-only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def legacy_load(base: Path, seg_dir: Path) -> list[dict]:
    with open(base, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    event_log = list(data.get("events", []))
    for p in sorted(seg_dir.glob("segment-*.jsonl")):
        with open(p, "rb") as fh:
            for line in fh.read().splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    v = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
                if isinstance(v, dict):
                    event_log.append(v)
    return event_log


if __name__ == "__main__":
    log = legacy_load(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps({"events": len(log)}))
