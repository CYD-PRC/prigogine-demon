"""Append-only segmented event stream with streaming / windowed reads.

Never loads a whole segment or the whole log via read_text(). Readers iterate
line-by-line. Appends only open files in append mode. There is no rewrite,
truncate, or delete API.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional


DEFAULT_SEGMENT_MAX_BYTES = 1_048_576  # 1 MiB soft cap per segment

# Process-local writer locks shared by every EventStream for the same resolved root.
# This is deliberately not a cross-process lock: external writers still follow the
# one-writer-per-chain rule. Callers must acquire tick locks before this write lock.
_WRITE_LOCKS: dict[str, threading.RLock] = {}
_WRITE_LOCKS_GUARD = threading.Lock()


def _write_lock_for(root: Path | str) -> threading.RLock:
    key = os.path.normcase(str(Path(root).resolve()))
    with _WRITE_LOCKS_GUARD:
        return _WRITE_LOCKS.setdefault(key, threading.RLock())


@dataclass(frozen=True)
class Event:
    event_id: str
    ts: float
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "ts": self.ts,
            "kind": self.kind,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Event":
        return cls(
            event_id=str(data["event_id"]),
            ts=float(data["ts"]),
            kind=str(data["kind"]),
            payload=dict(data.get("payload") or {}),
        )


class AppendOnlyError(RuntimeError):
    """Raised when a caller tries to mutate history."""


class EventStreamIntegrityError(RuntimeError):
    """A local event-stream line cannot be confirmed as a complete event."""

    def __init__(self, path: Path, offset: int, kind: str):
        self.path = Path(path)
        self.offset = int(offset)
        self.kind = str(kind)
        super().__init__(f"{self.path}:{self.offset}: {self.kind}")


class EventStream:
    """Disk-backed append-only JSONL segments under ``root/segments/``."""

    def __init__(
        self,
        root: Path | str,
        *,
        segment_max_bytes: int = DEFAULT_SEGMENT_MAX_BYTES,
    ) -> None:
        # slice 31: constructing a stream (also when only reading) never creates the
        # segments dir or an empty segment. A missing segments dir is absence.
        # Only this stream's own append (or its own explicit create_store at birth)
        # may bring the store into being.
        self.root = Path(root)
        self.segments_dir = self.root / "segments"
        self.segment_max_bytes = int(segment_max_bytes)
        self._lock = _write_lock_for(self.root)

    # --- path helpers -------------------------------------------------

    def _segment_index(self, path: Path) -> int:
        name = path.name
        return int(name[len("segment-") : -len(".jsonl")])

    def _ensure_segments_dir(self) -> None:
        """Own-write recovery: recreate this stream's segments dir if it was removed
        (no global fence). Only called from append / create_store, never from reads."""
        self.segments_dir.mkdir(parents=True, exist_ok=True)

    def store_exists(self) -> bool:
        """Read-only: True if this stream's segments dir exists. Creates nothing."""
        return self.segments_dir.is_dir()

    def _segment_paths(self) -> list[Path]:
        """Read-only listing. A missing segments dir yields [] and is not created."""
        try:
            entries = list(self.segments_dir.iterdir())
        except (FileNotFoundError, NotADirectoryError):
            return []
        paths = [
            p
            for p in entries
            if p.is_file() and p.name.startswith("segment-") and p.name.endswith(".jsonl")
        ]
        return sorted(paths, key=self._segment_index)

    def create_store(self) -> None:
        """Own establishment at birth (e.g. LocalColony.create): bring this body's own
        store into being with an empty first segment, so peers see an empty tail rather
        than absence. This is the owner creating its own store, not an observer."""
        with self._lock:
            self._ensure_segments_dir()
            if not self._segment_paths():
                (self.segments_dir / "segment-000001.jsonl").touch(exist_ok=True)

    def _next_segment_path(self) -> Path:
        paths = self._segment_paths()
        index = (self._segment_index(paths[-1]) + 1) if paths else 1
        return self.segments_dir / f"segment-{index:06d}.jsonl"

    def _active_segment(self) -> Path:
        # append path: this stream's own write may restore its own store.
        self._ensure_segments_dir()
        paths = self._segment_paths()
        if not paths:
            path = self._next_segment_path()
            path.touch(exist_ok=True)
            return path
        return paths[-1]

    # --- append (only mutation allowed) -------------------------------

    def append(self, kind: str, payload: Optional[dict[str, Any]] = None) -> Event:
        """Append one event. Creates a new segment when the soft cap is hit."""
        event = Event(
            event_id=str(uuid.uuid4()),
            ts=time.time(),
            kind=str(kind),
            payload=dict(payload or {}),
        )
        line = json.dumps(event.to_dict(), ensure_ascii=False, separators=(",", ":"))
        encoded = (line + "\n").encode("utf-8")

        with self._lock:
            path = self._active_segment()
            size = path.stat().st_size if path.exists() else 0
            if size > 0 and size + len(encoded) > self.segment_max_bytes:
                path = self._next_segment_path()
                path.touch(exist_ok=True)
            # O_APPEND | create; never truncate.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, encoded)
                os.fsync(fd)
            finally:
                os.close(fd)
        return event

    # Deliberately absent: rewrite, delete, truncate, replace, edit.

    def rewrite(self, *args: Any, **kwargs: Any) -> None:
        raise AppendOnlyError("audit is append-only; rewrite is forbidden")

    def delete_event(self, *args: Any, **kwargs: Any) -> None:
        raise AppendOnlyError("audit is append-only; delete is forbidden")

    def truncate(self, *args: Any, **kwargs: Any) -> None:
        raise AppendOnlyError("audit is append-only; truncate is forbidden")

    # --- streaming reads ----------------------------------------------

    def iter_events(
        self,
        *,
        after_event_id: Optional[str] = None,
        from_byte_offsets: Optional[dict[str, int]] = None,
    ) -> Iterator[tuple[Event, str, int]]:
        """Yield (event, segment_name, byte_offset_after_line).

        Reads line-by-line. Never calls Path.read_text() on a segment.
        If ``after_event_id`` is set, events up to and including that id are
        skipped. ``from_byte_offsets`` maps segment file name -> start byte.
        """
        skip = after_event_id is not None
        offsets = dict(from_byte_offsets or {})

        for path in self._segment_paths():
            start = int(offsets.get(path.name, 0))
            with open(path, "rb") as fh:
                if start:
                    fh.seek(start)
                while True:
                    line_start = fh.tell()
                    line = fh.readline()
                    if not line:
                        break
                    offset_after = fh.tell()
                    if not line.endswith(b"\n"):
                        raise EventStreamIntegrityError(path, line_start, "stream_torn_tail")
                    try:
                        text = line.decode("utf-8").strip()
                    except UnicodeDecodeError as exc:
                        raise EventStreamIntegrityError(path, line_start, "stream_invalid_utf8") from exc
                    if not text:
                        continue
                    try:
                        data = json.loads(text)
                    except ValueError as exc:
                        raise EventStreamIntegrityError(path, line_start, "stream_invalid_json") from exc
                    try:
                        event = Event.from_dict(data)
                    except (KeyError, TypeError, ValueError) as exc:
                        raise EventStreamIntegrityError(path, line_start, "stream_invalid_event") from exc
                    if skip:
                        if event.event_id == after_event_id:
                            skip = False
                        continue
                    yield event, path.name, offset_after

    def iter_window(self, *, max_events: int) -> Iterator[Event]:
        """Yield at most the last ``max_events`` events without loading all.

        Two-pass streaming: count, then skip until the window. Memory stays
        O(window), not O(log size).
        """
        if max_events <= 0:
            return
        total = 0
        for _event, _name, _off in self.iter_events():
            total += 1
        skip = max(0, total - max_events)
        seen = 0
        for event, _name, _off in self.iter_events():
            if seen < skip:
                seen += 1
                continue
            yield event

    def count_events(self) -> int:
        n = 0
        for _ in self.iter_events():
            n += 1
        return n
