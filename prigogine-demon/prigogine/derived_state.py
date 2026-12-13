"""Local derived state updated incrementally from the event stream.

Checkpoint = derived snapshot + last event_id + per-segment byte offsets,
so a restart resumes without replaying the entire history.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional

from .event_stream import Event, EventStream
from .gears import GEAR_NAMES, _parse_gear


@dataclass
class Checkpoint:
    last_event_id: Optional[str] = None
    byte_offsets: dict[str, int] = field(default_factory=dict)
    server_gear: int = 1
    gear_source: str = "bootstrap"
    event_counts: dict[str, int] = field(default_factory=dict)
    denied_count: int = 0
    allowed_count: int = 0
    upstream_absent_count: int = 0
    polls_ok: int = 0
    # slice 23: peer exchange fluctuations (local derived; discardable with ck)
    peer_absent_count: int = 0
    peer_observed_count: int = 0
    # slice 24/25: gear.set claims seen in a prototype event stream (never authority)
    gear_claim_count: int = 0
    last_claimed_gear: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Checkpoint":
        return cls(
            last_event_id=data.get("last_event_id"),
            byte_offsets=dict(data.get("byte_offsets") or {}),
            server_gear=int(data.get("server_gear") or 1),
            gear_source=str(data.get("gear_source") or "bootstrap"),
            event_counts=dict(data.get("event_counts") or {}),
            denied_count=int(data.get("denied_count") or 0),
            allowed_count=int(data.get("allowed_count") or 0),
            upstream_absent_count=int(data.get("upstream_absent_count") or 0),
            polls_ok=int(data.get("polls_ok") or 0),
            peer_absent_count=int(data.get("peer_absent_count") or 0),
            peer_observed_count=int(data.get("peer_observed_count") or 0),
            gear_claim_count=int(data.get("gear_claim_count") or 0),
            last_claimed_gear=_parse_gear(data.get("last_claimed_gear")),
        )


class DerivedState:
    """Apply events one-by-one; persist a checkpoint atomically."""

    def __init__(self, checkpoint_path: Path | str, *,
                 stream_gear_is_claim: bool = False) -> None:
        """stream_gear_is_claim: slice-24 flag, kept for call compatibility only.

        Slice 25: *any* prototype event-stream gear.set is a recorded claim
        (gear_claim_count / last_claimed_gear) and never updates server_gear,
        whatever this flag says and whatever ``source`` the payload carries (a writer
        of the stream can write source=api). The derived checkpoint's server_gear is a
        discardable cache, never an authorization input."""
        self.checkpoint_path = Path(checkpoint_path)
        self.stream_gear_is_claim = bool(stream_gear_is_claim)
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        self.state = self._load() or Checkpoint()

    def _load(self) -> Optional[Checkpoint]:
        if not self.checkpoint_path.exists():
            return None
        with open(self.checkpoint_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return Checkpoint.from_dict(data)

    def save(self) -> None:
        payload = json.dumps(self.state.to_dict(), ensure_ascii=False, indent=2)
        directory = self.checkpoint_path.parent
        fd, tmp_name = tempfile.mkstemp(prefix=".ckpt-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.checkpoint_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        try:
            os.chmod(self.checkpoint_path, 0o600)
        except OSError:
            pass

    def apply(self, event: Event, *, segment_name: str, offset_after: int) -> None:
        """Update derived state from one event; advance resume cursor."""
        kind = event.kind
        self.state.event_counts[kind] = self.state.event_counts.get(kind, 0) + 1
        payload = event.payload

        if kind == "gear.set":
            # slice 24/25: no prototype event stream can set the server gear.
            # gear.set is a recorded claim only; not distinguished by "source".
            self.state.gear_claim_count += 1
            gear = _parse_gear(payload.get("server_gear", payload.get("claimed_gear")))
            if gear is not None:
                self.state.last_claimed_gear = gear
        elif kind == "auth.decision":
            if payload.get("allowed"):
                self.state.allowed_count += 1
            else:
                self.state.denied_count += 1
        elif kind == "upstream.absent":
            self.state.upstream_absent_count += 1
        elif kind == "poll.ok":
            self.state.polls_ok += 1
        elif kind == "peer.absent":
            self.state.peer_absent_count += 1
        elif kind == "peer.observed":
            # Observation only. Peer claimed gears never update server_gear.
            self.state.peer_observed_count += 1

        self.state.last_event_id = event.event_id
        self.state.byte_offsets[segment_name] = int(offset_after)


    def _cursor_past_store(self, stream: EventStream) -> bool:
        """True when byte cursors no longer fit the on-disk segments."""
        paths = {p.name: p for p in stream._segment_paths()}
        if not paths and (self.state.last_event_id or self.state.byte_offsets):
            return True
        for name, off in self.state.byte_offsets.items():
            p = paths.get(name)
            if p is None:
                # Segment rolled away or store recreated without this name.
                # Not always "replaced"; only treat as past when ALL named
                # segments are missing and we still have a last_event_id.
                continue
            try:
                if int(off) > p.stat().st_size:
                    return True
            except OSError:
                return True
        if self.state.byte_offsets and paths:
            if all(name not in paths for name in self.state.byte_offsets):
                return True
        return False

    def _replay_from_scratch(self, stream: EventStream) -> int:
        """Discard local cursor and counters; rebuild from the current stream.

        Used when the stream store was locally recreated (Prigogine: derived
        state is disposable). Does not fence anything.
        """
        self.state = Checkpoint()
        applied = 0
        for event, segment_name, offset_after in stream.iter_events():
            self.apply(event, segment_name=segment_name, offset_after=offset_after)
            applied += 1
        self.save()
        return applied

    def catch_up(self, stream: EventStream) -> int:
        """Apply events after the checkpoint cursor. Returns number applied."""
        applied = 0
        # Prefer byte offsets when present; fall back to after_event_id.
        offsets = dict(self.state.byte_offsets) if self.state.byte_offsets else None
        after_id = None if offsets else self.state.last_event_id

        # If the local stream store was replaced (cursor past EOF, or we still
        # remember an id while segments are gone), drop discardable cursor and
        # replay. Avoid a full scan on the hot path when the cursor still fits.
        if self._cursor_past_store(stream):
            if self.state.last_event_id:
                known = any(
                    event.event_id == self.state.last_event_id
                    for event, _n, _o in stream.iter_events()
                )
                if not known:
                    return self._replay_from_scratch(stream)
            else:
                return self._replay_from_scratch(stream)

        for event, segment_name, offset_after in stream.iter_events(
            after_event_id=after_id,
            from_byte_offsets=offsets,
        ):
            # When using byte offsets, the first unread byte is already past
            # last_event_id; still guard against re-applying the same id.
            if self.state.last_event_id and event.event_id == self.state.last_event_id:
                self.state.byte_offsets[segment_name] = int(offset_after)
                continue
            self.apply(event, segment_name=segment_name, offset_after=offset_after)
            applied += 1
        if applied:
            self.save()
        return applied

    @property
    def server_gear(self) -> int:
        return self.state.server_gear

    @property
    def server_gear_name(self) -> str:
        return GEAR_NAMES.get(self.state.server_gear, "UNKNOWN")
