"""Slice 29: absence edges — record a change of absence, not every idle tick.

A fluctuation should be seen, but a continuous absence of the same kind is not a new
happening on every tick. The stream records the edges: absence begins
(upstream.absent / peer.absent) and absence ends (upstream.present / peer.present).
While the absence continues the body keeps ticking and does not fence.

Whether this body is *already* in an absence is read from this body's own
append-only stream: the most recent absence/recovery record for that upstream or
peer. No discardable cursor and no central ledger is consulted. If this body's own
stream is deleted, that memory is lost and the next absence is recorded again as a
new edge; that is accepted.

Only this body's *own* edge records count. A peer.observed record (an observation of a
peer's event) is not this body's own upstream/peer edge and is ignored here.

This module does not touch authorization.
"""

from __future__ import annotations

from typing import Any, Optional

UPSTREAM_ABSENT_KIND = "upstream.absent"
UPSTREAM_PRESENT_KIND = "upstream.present"
PEER_ABSENT_KIND = "peer.absent"
PEER_PRESENT_KIND = "peer.present"

ABSENCE_EDGE_KINDS = frozenset({
    UPSTREAM_ABSENT_KIND, UPSTREAM_PRESENT_KIND, PEER_ABSENT_KIND, PEER_PRESENT_KIND,
})


class AbsenceEdgeMemory:
    """Latest edge per subject, derived from one body's own stream (streaming read).

    upstream: None | "upstream.absent" | "upstream.present"
    peers: peer_id -> "peer.absent" | "peer.present"
    """

    def __init__(self, stream: Any, *, load: bool = True) -> None:
        self.stream = stream
        self.upstream: Optional[str] = None
        self.peers: dict[str, str] = {}
        self.readable = True
        if load:
            self._load()

    def feed(self, event: Any) -> None:
        """Fold one own-stream event into this memory (slice 30: lets a caller that
        already reads this body's own stream once feed the edge memory too)."""
        kind = event.kind
        if kind not in ABSENCE_EDGE_KINDS:
            return
        payload = event.payload if isinstance(event.payload, dict) else {}
        if kind in (UPSTREAM_ABSENT_KIND, UPSTREAM_PRESENT_KIND):
            self.upstream = kind
        else:
            pid = payload.get("peer_id")
            if pid is not None:
                self.peers[str(pid)] = kind

    def _load(self) -> None:
        try:
            for event, _seg, _off in self.stream.iter_events():
                self.feed(event)
        except OSError:
            # Own stream unreadable right now: no edge memory. Do not fence; the
            # caller simply records the edge as if it were new.
            self.readable = False

    # --- upstream -----------------------------------------------------

    def upstream_is_absent(self) -> bool:
        return self.upstream == UPSTREAM_ABSENT_KIND

    def note_upstream_absent(self) -> bool:
        """Upstream empty this tick. Returns True if this is a new absence edge."""
        if self.upstream == UPSTREAM_ABSENT_KIND:
            return False
        self.upstream = UPSTREAM_ABSENT_KIND
        return True

    def note_upstream_present(self) -> bool:
        """Upstream had work this tick. Returns True if this ends a recorded absence."""
        if self.upstream != UPSTREAM_ABSENT_KIND:
            return False
        self.upstream = UPSTREAM_PRESENT_KIND
        return True

    # --- peers ----------------------------------------------------------

    def peer_is_absent(self, peer_id: str) -> bool:
        return self.peers.get(str(peer_id)) == PEER_ABSENT_KIND

    def note_peer_absent(self, peer_id: str) -> bool:
        if self.peer_is_absent(peer_id):
            return False
        self.peers[str(peer_id)] = PEER_ABSENT_KIND
        return True

    def note_peer_present(self, peer_id: str) -> bool:
        if not self.peer_is_absent(peer_id):
            return False
        self.peers[str(peer_id)] = PEER_PRESENT_KIND
        return True
