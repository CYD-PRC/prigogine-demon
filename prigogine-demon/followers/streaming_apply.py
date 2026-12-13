"""Streaming, checkpointed replacement for B follower's _apply_local_committed.

Source compared against: B /opt/smmb-consensus/follower.py
sha256 4400032d74f2c4b09dab973f9eda0e5d1f280159373e6465ff1f857f26a19414
(read-only via the user's desktop, 2026-12-10 CST). Prototype only; NOT deployed.

Original (follower.py:178-197) on every call:
  - LOG.read_text().splitlines()  -> whole 335 MB log in memory
  - for each line: skip blank / bad JSON; idx = int(entry.get("index") or 0)
      skip if idx <= applied_index; skip if idx > commit_index
      _apply(entry, commit_index, commit_proofs[str(idx)] or {})
      state["applied_index"] = idx; _save_state(state)   (10.5 MB state each time)

This version keeps the same per-line decisions and the same _apply callback,
but:
  - reads the log line by line from a byte-offset cursor (never whole-file)
  - fast path: if log unchanged since last pass and commit_index unchanged,
    does no I/O on the log at all
  - persists state + cursor together in ONE atomic file at a bounded cadence
    (every N applied entries or T seconds, plus end of pass), see CRASH WINDOW
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

CURSOR_KEY = "apply_cursor"
CURSOR_VERSION = 1

ApplyFn = Callable[[dict, int, dict], None]
SaveFn = Callable[[dict], None]


@dataclass
class ApplyStats:
    lines_read: int = 0
    bytes_read: int = 0
    applied: int = 0
    state_saves: int = 0
    fast_path: bool = False
    cursor_reset: Optional[str] = None
    stopped_at_partial_line: bool = False
    start_offset: int = 0
    end_offset: int = 0


def _log_identity(path: Path) -> Optional[dict]:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return {"dev": st.st_dev, "ino": st.st_ino, "size": st.st_size}


def _head_fingerprint(path: Path, upto: int, nbytes: int = 256) -> str:
    """Hash of the first min(upto, nbytes) bytes, to detect rewrite-in-place."""
    import hashlib

    n = min(upto, nbytes)
    if n <= 0:
        return ""
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read(n)).hexdigest()


def atomic_save_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(value, ensure_ascii=False, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class StreamingCommittedApplier:
    """Drop-in for ``_apply_local_committed(state)``.

    ``state`` is the follower state dict (mutated in place, like the original).
    The cursor lives under ``state[CURSOR_KEY]`` so state and cursor are
    written by the same atomic ``save_state`` call.
    """

    def __init__(
        self,
        log_path: Path | str,
        apply_fn: ApplyFn,
        save_state: SaveFn,
        *,
        save_every_applied: int = 500,
        save_every_seconds: float = 2.0,
        trust_unchanged_log: bool = True,
    ) -> None:
        self.log_path = Path(log_path)
        self.apply_fn = apply_fn
        self.save_state = save_state
        self.save_every_applied = max(1, int(save_every_applied))
        self.save_every_seconds = float(save_every_seconds)
        self.trust_unchanged_log = trust_unchanged_log
        self.last_stats = ApplyStats()

    # -- cursor ------------------------------------------------------------

    def _valid_cursor(self, state: dict, ident: dict) -> tuple[int, Optional[str]]:
        cur = state.get(CURSOR_KEY)
        if not isinstance(cur, dict) or cur.get("version") != CURSOR_VERSION:
            return 0, None if cur is None else "cursor_missing_or_old_version"
        offset = cur.get("offset")
        if not isinstance(offset, int) or offset < 0:
            return 0, "cursor_offset_invalid"
        if cur.get("dev") != ident["dev"] or cur.get("ino") != ident["ino"]:
            return 0, "log_inode_changed"
        if ident["size"] < int(cur.get("size_at_scan") or 0):
            return 0, "log_shrank"
        if offset > ident["size"]:
            return 0, "cursor_beyond_eof"
        if offset > 0:
            with open(self.log_path, "rb") as fh:
                fh.seek(offset - 1)
                if fh.read(1) != b"\n":
                    return 0, "cursor_not_on_line_boundary"
        if cur.get("head") != _head_fingerprint(self.log_path, offset):
            return 0, "log_head_changed"
        return offset, None

    def _make_cursor(self, offset: int, ident: dict, commit_index: int, blocked: bool) -> dict:
        return {
            "version": CURSOR_VERSION,
            "offset": int(offset),
            "dev": ident["dev"],
            "ino": ident["ino"],
            "size_at_scan": ident["size"],
            "head": _head_fingerprint(self.log_path, offset),
            "commit_index_at_scan": int(commit_index),
            "blocked_on_uncommitted": bool(blocked),
        }

    # -- main --------------------------------------------------------------

    def __call__(self, state: dict) -> ApplyStats:
        stats = ApplyStats()
        self.last_stats = stats
        ident = _log_identity(self.log_path)
        if ident is None:
            return stats

        commit_index = int(state.get("commit_index") or 0)
        offset, reset_reason = self._valid_cursor(state, ident)
        stats.cursor_reset = reset_reason
        stats.start_offset = offset

        cur = state.get(CURSOR_KEY) if isinstance(state.get(CURSOR_KEY), dict) else {}
        if (
            self.trust_unchanged_log
            and reset_reason is None
            and cur
            and (offset == ident["size"] or bool(cur.get("blocked_on_uncommitted")))
            and int(cur.get("size_at_scan") or -1) == ident["size"]
            and int(cur.get("commit_index_at_scan") or -1) == commit_index
        ):
            # Nothing appended and commit point unchanged: nothing can be newly
            # applicable. Original would still reread the whole file here.
            stats.fast_path = True
            stats.end_offset = offset
            return stats

        applied_index = int(state.get("applied_index") or 0)
        proofs = state.get("commit_proofs") or {}
        resume_offset = offset
        blocked = False
        applied_since_save = 0
        last_save = time.monotonic()
        dirty = False

        def persist() -> None:
            nonlocal applied_since_save, last_save, dirty
            state[CURSOR_KEY] = self._make_cursor(resume_offset, ident, commit_index, blocked)
            self.save_state(state)
            stats.state_saves += 1
            applied_since_save = 0
            last_save = time.monotonic()
            dirty = False

        with open(self.log_path, "rb") as fh:
            fh.seek(offset)
            while True:
                line_start = fh.tell()
                raw = fh.readline()
                if not raw:
                    break
                stats.lines_read += 1
                stats.bytes_read += len(raw)
                complete = raw.endswith(b"\n")
                line = raw.decode("utf-8")  # UnicodeDecodeError propagates, as read_text
                # str.splitlines() semantics for the line content:
                text_line = line[:-1] if complete else line
                if text_line.endswith("\r"):
                    text_line = text_line[:-1]

                if not complete:
                    try:
                        json.loads(text_line)
                    except Exception:
                        # Torn append in progress: do not consume; retry next pass.
                        stats.stopped_at_partial_line = True
                        break

                entry = None
                if text_line.strip():
                    try:
                        entry = json.loads(text_line)
                    except Exception:
                        entry = None

                line_end = fh.tell()
                if entry is not None:
                    idx = int(entry.get("index") or 0)
                    if idx > commit_index:
                        if not blocked:
                            blocked = True
                            resume_offset = line_start
                            dirty = True
                    elif idx > applied_index:
                        self.apply_fn(entry, commit_index, proofs.get(str(idx)) or {})
                        applied_index = idx
                        state["applied_index"] = idx
                        stats.applied += 1
                        applied_since_save += 1
                        dirty = True
                if not blocked:
                    resume_offset = line_end

                if applied_since_save and (
                    applied_since_save >= self.save_every_applied
                    or time.monotonic() - last_save >= self.save_every_seconds
                ):
                    persist()

        end_ident = _log_identity(self.log_path) or ident
        # Record size as of end of scan so appended-after-scan data is detected.
        ident = end_ident
        if dirty or reset_reason is not None or not cur:
            persist()
        stats.end_offset = resume_offset
        return stats
