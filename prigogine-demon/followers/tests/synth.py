"""Synthetic follower-log generator shaped like B's consensus entries."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

PAD = "p" * 3800  # ~4.3 KB/line, matching B: 335,104,006 bytes / 76,925 lines


def make_entry(index: int, prev_hash: str | None, *, with_row: bool = True) -> dict:
    payload: dict = {"note": PAD}
    if with_row:
        payload["task_row"] = {"task_id": f"t{index}", "status": "done", "n": index}
    entry = {
        "index": index,
        "term": 1,
        "leader": "server-a-01",
        "kind": "task_snapshot",
        "created_at": "2026-12-10T00:00:00Z",
        "prev_hash": prev_hash,
        "payload": payload,
    }
    entry["hash"] = hashlib.sha256(
        json.dumps({k: v for k, v in entry.items() if k != "hash"},
                   ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()
    return entry


def write_log(path: Path, n: int, *, blank_every: int = 0, bad_every: int = 0) -> None:
    prev = None
    with open(path, "wb") as fh:
        for i in range(1, n + 1):
            e = make_entry(i, prev)
            prev = e["hash"]
            fh.write((json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n").encode())
            if blank_every and i % blank_every == 0:
                fh.write(b"\n")
            if bad_every and i % bad_every == 0:
                fh.write(b"{not json\n")
