"""Synthetic follower log with task_row, command_rows and mind_state payloads.

Mirrors the payload shape A puts into consensus entries (smmb_route snapshot:
task row + command_rows) and the mind contract v1 candidate format.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-b"))
import smmb_mind_contract as mc  # noqa: E402

PAD = "p" * 3600

TASKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    body_id TEXT,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    leased_until REAL,
    finished_at REAL,
    duration_ms INTEGER,
    error TEXT,
    output_json TEXT
);
"""


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(TASKS_SCHEMA)
    conn.commit()
    conn.close()


def _hash(entry: dict) -> str:
    return hashlib.sha256(json.dumps(
        {k: v for k, v in entry.items() if k != "hash"},
        ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def build(n: int, *, pad: bool = True, tasks: int = 500) -> tuple[list[dict], dict]:
    """Return (entries, commit_proofs)."""
    entries, proofs = [], {}
    prev = None
    for i in range(1, n + 1):
        t = i % tasks
        payload: dict = {}
        if pad:
            payload["note"] = PAD
        payload["task_row"] = {
            "task_id": f"task-{t:05d}", "kind": "put_file", "spec_json": "{}",
            "body_id": "server-b-01", "status": "done" if i % 3 else "running",
            "created_at": float(t),
        }
        payload["command_rows"] = [{
            "command_id": f"cmd-{i:07d}", "at": f"2026-12-10T00:00:{i % 60:02d}Z",
            "task_id": f"task-{t:05d}", "command": "finish", "old_status": "running",
            "new_status": "done", "body_id": "server-b-01", "idempotency_key": None,
            "lease_epoch": 1, "details": None,
        }]
        entry = {
            "index": i, "term": 1, "leader": "server-a-01", "kind": "task_snapshot",
            "created_at": "2026-12-10T00:00:00Z", "prev_hash": prev, "payload": payload,
        }
        if i % 10 == 0:
            payload["mind_state"] = {
                "schema": mc.SCHEMA, "mind_epoch": i // 10, "leader": "server-a-01",
                "term": 1, "commit_index": i,
                "sc": {"dynamic_sc": 1.0, "gear": 3, "policy_mode": "normal"},
            }
        entry["hash"] = _hash(entry)
        prev = entry["hash"]
        proofs[str(i)] = {"entry_index": i, "entry_hash": entry["hash"],
                          "quorum": ["server-a-01", "server-b-01"]}
        entries.append(entry)
    return entries, proofs


def write_log(path: Path, entries: list[dict]) -> None:
    with open(path, "wb") as fh:
        for e in entries:
            fh.write((json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n").encode())
