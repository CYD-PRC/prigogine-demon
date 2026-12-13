#!/usr/bin/env python3
"""Pull-based SMMB consensus follower (B/C).

Polls A's /api/body/ops/consensus/tail, appends entries locally, acks the
leader, and applies committed task DB snapshots. No leader -> follower push
is required, which matches the one-way network availability.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

import smmb_mind_contract as mind_contract

# PROTOTYPE (not deployed): streaming committed-apply with byte-offset cursor.
from streaming_apply import StreamingCommittedApplier

CORE = os.environ.get("SMMB_CORE_URL", "http://127.0.0.1:5000").rstrip("/")
NODE = os.environ.get("SMMB_BODY_ID", "unknown")
INTERVAL = float(os.environ.get("SMMB_CONSENSUS_POLL", "1.0"))
ROOT = Path(os.environ.get("SMMB_CONSENSUS_FOLLOWER_DIR", "/var/lib/smmb-consensus"))
LOG = ROOT / "follower-log.jsonl"
STATE = ROOT / "follower-state.json"
MIND_STATE = ROOT / "mind-state.json"
DB = Path(os.environ.get("SMMB_FOLLOWER_DB", "/var/lib/smmb-replica/tasks.db"))
OPS_ENV_CANDIDATES = ("/etc/smmb-ops.env", "/etc/smmb-ops-client.env")


def _ops_token() -> str:
    for path in OPS_ENV_CANDIDATES:
        try:
            for line in Path(path).read_text(encoding="utf-8").splitlines():
                if line.startswith("SMMB_OPS_TOKEN="):
                    return line.split("=", 1)[1].strip()
        except OSError:
            continue
    return ""


def _http(path: str, payload: dict | None = None, token: str = "") -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(CORE + path, data=data,
                                 method="POST" if data else "GET")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {"ok": True}
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode())
        except Exception:
            return {"ok": False, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"term": 0, "last_index": 0, "commit_index": 0,
                "last_hash": None, "applied_index": 0}


def _save_state(state: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


def _canonical(entry: dict) -> str:
    return hashlib.sha256(json.dumps(
        {k: v for k, v in entry.items() if k != "hash"},
        ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _append_log(entry: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _load_mind_state() -> dict:
    try:
        value = json.loads(MIND_STATE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _save_mind_state(value: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = MIND_STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, MIND_STATE)


def _apply(entry: dict, commit_index: int, commit_proof: dict) -> None:
    payload = entry.get("payload") or {}
    mind_state = payload.get("mind_state")
    if isinstance(mind_state, dict):
        result = mind_contract.apply_committed(
            _load_mind_state(), mind_state, entry, commit_index, commit_proof)
        if result["changed"]:
            _save_mind_state(result["authority"])
        elif result["reason"] not in ("idempotent", "stale_mind_state"):
            raise ValueError(result["reason"])
    row = payload.get("task_row")
    command_rows = payload.get("command_rows") or []
    if not row and not command_rows:
        return
    DB.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    last_exc = None
    for _ in range(3):
        try:
            conn = sqlite3.connect(DB, timeout=10)
            try:
                # Leader-origin replica DBs may carry command-log triggers.
                # Drop them before applying task_row, otherwise applying the row
                # synthesizes an extra local command before replicated rows land.
                conn.execute("DROP TRIGGER IF EXISTS task_cmd_ai")
                conn.execute("DROP TRIGGER IF EXISTS task_cmd_au")
                if row:
                    cols = list(row.keys())
                    placeholders = ",".join("?" for _ in cols)
                    sql = f"INSERT OR REPLACE INTO tasks ({','.join(cols)}) VALUES ({placeholders})"
                    conn.execute(sql, [row[c] for c in cols])
                if command_rows:
                    conn.execute(
                        "CREATE TABLE IF NOT EXISTS task_commands ("
                        "seq INTEGER PRIMARY KEY AUTOINCREMENT,"
                        "command_id TEXT NOT NULL UNIQUE,"
                        "at TEXT NOT NULL,"
                        "task_id TEXT NOT NULL,"
                        "command TEXT NOT NULL,"
                        "old_status TEXT,"
                        "new_status TEXT,"
                        "body_id TEXT,"
                        "idempotency_key TEXT,"
                        "lease_epoch INTEGER,"
                        "details TEXT)"
                    )
                    command_cols = (
                        "command_id", "at", "task_id", "command", "old_status",
                        "new_status", "body_id", "idempotency_key", "lease_epoch",
                        "details",
                    )
                    for command in command_rows:
                        conn.execute(
                            "INSERT OR REPLACE INTO task_commands "
                            "(" + ",".join(command_cols) + ") VALUES ("
                            + ",".join("?" for _ in command_cols) + ")",
                            [command.get(col) for col in command_cols],
                        )
                conn.commit()
            finally:
                conn.close()
            return
        except Exception as exc:
            last_exc = exc
            time.sleep(0.3)
    raise last_exc


def _apply_local_committed_legacy(state: dict) -> None:
    """Original implementation, kept for comparison only (whole-file read)."""
    if not LOG.exists():
        return
    for line in LOG.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue
        idx = int(entry.get("index") or 0)
        if idx <= int(state.get("applied_index") or 0):
            continue
        if idx > int(state.get("commit_index") or 0):
            continue
        _apply(entry, int(state.get("commit_index") or 0),
               (state.get("commit_proofs") or {}).get(str(idx)) or {})
        state["applied_index"] = idx
        _save_state(state)


_STREAMING_APPLIER: StreamingCommittedApplier | None = None


def _apply_local_committed(state: dict) -> None:
    """Streaming replacement: same decisions as legacy, bounded memory.

    Saves state + cursor at a bounded cadence instead of after every entry.
    """
    global _STREAMING_APPLIER
    if _STREAMING_APPLIER is None or _STREAMING_APPLIER.log_path != LOG:
        _STREAMING_APPLIER = StreamingCommittedApplier(
            LOG,
            _apply,
            _save_state,
            save_every_applied=int(os.environ.get("SMMB_FOLLOWER_CKPT_ENTRIES", "500")),
            save_every_seconds=float(os.environ.get("SMMB_FOLLOWER_CKPT_SECONDS", "2")),
        )
    _STREAMING_APPLIER(state)


def main() -> int:
    token = _ops_token()
    state = _load_state()
    try:
        _apply_local_committed(state)
    except Exception as exc:
        state["last_error"] = f"startup apply: {type(exc).__name__}: {exc}"
        _save_state(state)
    while True:
        try:
            body = _http(f"/api/body/ops/consensus/tail?after_index={state['last_index']}&limit=100",
                         token=token)
            if not body.get("ok"):
                state["last_error"] = body.get("error")
                _save_state(state)
                time.sleep(INTERVAL)
                continue
            leader_term = int(body.get("term") or 0)
            if leader_term < int(state.get("term") or 0):
                state["last_error"] = f"stale leader term {leader_term}"
                _save_state(state)
                time.sleep(INTERVAL)
                continue
            state["term"] = leader_term
            state["leader"] = body.get("leader")
            commit_index = int(body.get("commit_index") or 0)
            entries = body.get("entries") or []
            batch_tip = int(entries[-1].get("index") or 0) if entries else 0
            for entry in entries:
                idx = int(entry.get("index") or 0)
                if idx <= int(state.get("last_index") or 0):
                    continue
                if idx != int(state.get("last_index") or 0) + 1:
                    raise RuntimeError(f"index gap: {idx} after {state.get('last_index')}")
                if state.get("last_hash") and entry.get("prev_hash") != state.get("last_hash"):
                    raise RuntimeError(f"prev_hash mismatch at {idx}")
                if _canonical(entry) != entry.get("hash"):
                    raise RuntimeError(f"entry hash mismatch at {idx}")
                _append_log(entry)
                state["last_index"] = idx
                state["last_hash"] = entry.get("hash")
                # Acknowledge only the fully verified batch tip. Committing the
                # tip implicitly commits its verified predecessors and avoids
                # making the leader reread the full log once per entry.
                if idx == batch_tip:
                    ack = _http("/api/body/ops/consensus/ack", {
                        "node": NODE, "term": leader_term,
                        "index": idx, "hash": entry.get("hash"),
                    }, token=token)
                    if ack.get("ok"):
                        commit_index = max(commit_index, int(ack.get("commit_index") or 0))
                    else:
                        state["last_error"] = ack.get("error")
                _save_state(state)
            state["commit_index"] = max(int(state.get("commit_index") or 0), commit_index)
            state.setdefault("commit_proofs", {}).update(body.get("commit_proofs") or {})
            try:
                _apply_local_committed(state)
            except Exception as exc:
                state["last_error"] = f"apply: {type(exc).__name__}: {exc}"
            for entry in entries:
                idx = int(entry.get("index") or 0)
                if idx <= int(state.get("applied_index") or 0):
                    continue
                if idx <= int(state.get("commit_index") or 0):
                    _apply(entry, int(state.get("commit_index") or 0),
               (state.get("commit_proofs") or {}).get(str(idx)) or {})
                    state["applied_index"] = idx
            state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            state["last_error"] = None
            _save_state(state)
        except Exception as exc:
            state["last_error"] = f"{type(exc).__name__}: {exc}"
            _save_state(state)
            print(json.dumps({"ok": False, "error": state["last_error"]}), flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())
