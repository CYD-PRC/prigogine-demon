"""Slice 30: observe a peer's absence/recovery edges by the peer edge event's own id.

A second absence (after a recovery) is a new fluctuation: the peer records a new
peer.absent edge with a new event id, and this body observes it once. The same peer
edge event is never observed twice, even when the discardable peer cursor is dropped.
Peer peer.observed is still not re-recorded. Idle does not grow. Intake stays once.
Nothing fences. Authorization unchanged.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "audit_chain")):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import (  # noqa: E402
    LocalColony,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    WORK_INTAKE_KIND,
)

PEER_PRESENT_KIND = "peer.present"
EDGE_KINDS = (PEER_ABSENT_KIND, PEER_PRESENT_KIND, "upstream.absent", "upstream.present")


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _own_peer_edges(body, about):
    """This body's own peer.absent / peer.present about `about` (not observations)."""
    return [(e.kind, e.event_id) for e, _, _ in body.stream.iter_events()
            if e.kind in (PEER_ABSENT_KIND, PEER_PRESENT_KIND)
            and e.payload.get("peer_id") == about]


def _observed_edges_from(body, src, about=None):
    """peer.observed records in body about src's edge events."""
    out = []
    for e, _, _ in body.stream.iter_events():
        if e.kind != PEER_OBSERVED_KIND:
            continue
        p = e.payload
        if p.get("peer_id") != src or p.get("peer_kind") not in EDGE_KINDS:
            continue
        if about is not None and p.get("peer_edge_about") != about:
            continue
        out.append((p.get("peer_kind"), p.get("peer_event_id")))
    return out


class ObserveAbsenceEdgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")
        self.c_stream = self.root / "body-c" / "stream"

    def tearDown(self):
        self.tmp.cleanup()

    def _ab(self, n):
        """Only a and b tick. Reading c's stream never recreates c's segments dir
        (slice 31), so a read cannot make c look present."""
        for _ in range(n):
            ra = self.a.tick()
            rb = self.b.tick()
            self.assertFalse(ra["fenced"])
            self.assertFalse(rb["fenced"])

    def _c_returns_by_own_append(self):
        """slice 31: c comes back only by appending to its own stream (own recovery).
        Constructing an EventStream on c's path is a read and creates nothing."""
        self.colony.body("body-c").stream.append("c.own", {"by": "body-c"})

    def _c_absent_back_absent(self):
        self._ab(3)                       # idle settle
        shutil.rmtree(self.c_stream)
        self._ab(4)                       # first absence
        self._c_returns_by_own_append()   # c's stream store exists again (c's own write)
        self._ab(4)                       # recovery
        shutil.rmtree(self.c_stream)
        self._ab(4)                       # second absence

    # 1: second absence is observed once, with the recovery in between ----
    def test_second_absence_observed_once(self):
        self._c_absent_back_absent()
        a_edges = _own_peer_edges(self.a, "body-c")
        self.assertEqual([k for k, _ in a_edges],
                         [PEER_ABSENT_KIND, PEER_PRESENT_KIND, PEER_ABSENT_KIND])
        b_sees = _observed_edges_from(self.b, "body-a", about="body-c")
        self.assertEqual([k for k, _ in b_sees],
                         [PEER_ABSENT_KIND, PEER_PRESENT_KIND, PEER_ABSENT_KIND])
        # b observed exactly a's edge events, by their ids, each once
        self.assertEqual([i for _, i in b_sees], [i for _, i in a_edges])
        self.assertEqual(len(set(i for _, i in b_sees)), 3)

    # 2: repeated ticks and dropped peer cursor do not re-observe -----------
    def test_repeated_ticks_and_cursor_drop_no_duplicate_observation(self):
        self._c_absent_back_absent()
        before = _observed_edges_from(self.b, "body-a")
        self._ab(5)
        self.b.discard_peer_cursors()
        self.a.discard_peer_cursors()
        self._ab(5)
        after = _observed_edges_from(self.b, "body-a")
        self.assertEqual(before, after)
        ids = [i for _, i in after]
        self.assertEqual(len(ids), len(set(ids)))
        # no observation of an observation (slice 28)
        for e in _events(self.b.stream, PEER_OBSERVED_KIND):
            self.assertNotEqual(e.payload.get("peer_kind"), PEER_OBSERVED_KIND)

    # 3: idle many rounds: event counts stop growing -----------------------
    def test_idle_counts_do_not_grow(self):
        counts = []
        for _ in range(12):
            self.colony.tick_all()
            counts.append((self.a.stream.count_events(), self.b.stream.count_events()))
        self.assertEqual(len(set(counts[3:])), 1, counts)

    def test_after_second_absence_counts_settle(self):
        self._c_absent_back_absent()
        counts = []
        for _ in range(6):
            self._ab(1)
            counts.append((self.a.stream.count_events(), self.b.stream.count_events()))
        self.assertEqual(len(set(counts[1:])), 1, counts)

    # 4: c absent, back, absent again while a offers work -> intake once ----
    def test_intake_still_once_across_two_absences(self):
        self._ab(2)
        self.a.offer_work("w30", action="observe")
        self._ab(2)
        shutil.rmtree(self.c_stream)
        self._ab(3)
        self._c_returns_by_own_append()
        self._ab(3)
        shutil.rmtree(self.c_stream)
        self._ab(3)
        self.b.discard_peer_cursors()
        self._ab(3)
        intakes = [e for e in _events(self.b.stream, WORK_INTAKE_KIND)
                   if e.payload.get("work_id") == "w30"]
        self.assertEqual(len(intakes), 1)

    # 5: one pass over own stream for the pull memories ---------------------
    def test_pull_peers_reads_own_stream_full_once(self):
        for _ in range(3):
            self.colony.tick_all()
        orig = EventStream.iter_events
        full = []
        own_root = self.a.stream.root

        def spy(stream, *args, **kwargs):
            if stream.root == own_root and not kwargs.get("from_byte_offsets") \
                    and kwargs.get("after_event_id") is None:
                full.append(1)
            return orig(stream, *args, **kwargs)

        EventStream.iter_events = spy
        try:
            self.a.pull_peers()
        finally:
            EventStream.iter_events = orig
        self.assertEqual(len(full), 1)

    # 6: authorization unchanged ---------------------------------------------
    def test_authorization_unknown_denies(self):
        self._c_absent_back_absent()
        self.b.set_own_gear(4, source="local")
        self.b.enqueue({"id": "s1", "action": "shell", "claimed_gear": 4})
        r = self.b.tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["decision"]["allowed"])
        self.assertIsNone(r["decision"]["server_gear"])
        self.assertFalse(r["fenced"])


if __name__ == "__main__":
    unittest.main()
