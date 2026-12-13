"""Slice 31: reading a stream never resurrects it.

Constructing EventStream, count_events, iter_events, iter_window and peer reads do
not create the segments dir or an empty segment. A missing segments dir is absence.
Only the owning body's own append restores its own store. The restored recovery that
peers see is written by the owner itself. Slice 30 behaviour is kept.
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


def _own_peer_edges(body, about):
    return [e.kind for e, _, _ in body.stream.iter_events()
            if e.kind in (PEER_ABSENT_KIND, PEER_PRESENT_KIND)
            and e.payload.get("peer_id") == about]


def _observed_edges_from(body, src, about):
    out = []
    for e, _, _ in body.stream.iter_events():
        if e.kind != PEER_OBSERVED_KIND:
            continue
        p = e.payload
        if p.get("peer_id") == src and p.get("peer_edge_about") == about \
                and p.get("peer_kind") in (PEER_ABSENT_KIND, PEER_PRESENT_KIND):
            out.append((p.get("peer_kind"), p.get("peer_event_id")))
    return out


class ReadDoesNotResurrectStreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    # 1: constructing / counting / iterating a missing store creates nothing ---
    def test_construct_and_read_missing_store_creates_nothing(self):
        root = self.root / "gone" / "stream"
        s = EventStream(root)
        self.assertFalse(root.exists())
        self.assertFalse(s.store_exists())
        self.assertEqual(s.count_events(), 0)
        self.assertEqual(list(s.iter_events()), [])
        self.assertEqual(list(s.iter_window(max_events=5)), [])
        self.assertEqual(s._segment_paths(), [])
        self.assertFalse(root.exists())

    def test_read_after_segments_deleted_does_not_recreate(self):
        root = self.root / "s"
        s = EventStream(root)
        s.append("x", {"n": 1})
        self.assertEqual(s.count_events(), 1)
        shutil.rmtree(root / "segments")
        reader = EventStream(root)          # construct for reading
        self.assertEqual(reader.count_events(), 0)
        list(reader.iter_events())
        list(reader.iter_window(max_events=3))
        s.count_events()                    # the original handle too
        self.assertFalse((root / "segments").exists())

    # 2: own append restores own store ---------------------------------------
    def test_own_append_restores_own_store(self):
        root = self.root / "s"
        s = EventStream(root)
        s.append("x", {"n": 1})
        shutil.rmtree(root / "segments")
        ev = s.append("own.recovery", {"by": "self"})
        self.assertTrue((root / "segments").is_dir())
        kinds = [e.kind for e, _, _ in s.iter_events()]
        self.assertEqual(kinds, ["own.recovery"])
        self.assertEqual(s.count_events(), 1)
        self.assertEqual(ev.kind, "own.recovery")

    def test_colony_birth_establishes_own_stores(self):
        col = LocalColony.create(self.root / "c")
        for bid in ("body-a", "body-b", "body-c"):
            self.assertTrue((self.root / "c" / bid / "stream" / "segments").is_dir())


class ReadDoesNotResurrectPeerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")
        self.c = self.colony.body("body-c")
        self.c_stream = self.root / "body-c" / "stream"
        self.c_segments = self.c_stream / "segments"

    def tearDown(self):
        self.tmp.cleanup()

    def _ab(self, n):
        for _ in range(n):
            ra = self.a.tick()
            rb = self.b.tick()
            self.assertFalse(ra["fenced"])
            self.assertFalse(rb["fenced"])

    # 3: c's segments deleted; reading c does not bring c back ----------------
    def test_reading_absent_c_keeps_absent_and_no_peer_present(self):
        self._ab(3)
        shutil.rmtree(self.c_segments)
        self.assertFalse(self.c_segments.exists())
        EventStream(self.c_stream).count_events()
        list(EventStream(self.c_stream).iter_events())
        self.assertFalse(self.c_segments.exists())
        self._ab(4)
        # even if someone "reads" c between ticks
        EventStream(self.c_stream).count_events()
        self._ab(3)
        self.assertFalse(self.c_segments.exists())
        for body in (self.a, self.b):
            self.assertEqual(_own_peer_edges(body, "body-c"), [PEER_ABSENT_KIND], body.body_id)

    # 4: c appends itself -> peers see recovery written by c ------------------
    def test_c_own_append_restores_and_peers_see_recovery(self):
        self._ab(3)
        shutil.rmtree(self.c_segments)
        self._ab(3)
        EventStream(self.c_stream).count_events()
        self.assertFalse(self.c_segments.exists())
        self.c.stream.append("c.own", {"by": "body-c"})
        self.assertTrue(self.c_segments.is_dir())
        self._ab(3)
        for body in (self.a, self.b):
            self.assertEqual(_own_peer_edges(body, "body-c"),
                             [PEER_ABSENT_KIND, PEER_PRESENT_KIND], body.body_id)

    # 5: slice 30 kept: second absence is still observed -----------------------
    def test_second_absence_still_observed(self):
        self._ab(3)
        shutil.rmtree(self.c_segments)
        self._ab(3)
        EventStream(self.c_stream).count_events()
        self._ab(2)
        self.c.stream.append("c.own", {"n": 1})
        self._ab(3)
        shutil.rmtree(self.c_segments)
        self._ab(3)
        EventStream(self.c_stream).count_events()
        self._ab(2)
        self.assertFalse(self.c_segments.exists())
        expected = [PEER_ABSENT_KIND, PEER_PRESENT_KIND, PEER_ABSENT_KIND]
        self.assertEqual(_own_peer_edges(self.a, "body-c"), expected)
        b_sees = _observed_edges_from(self.b, "body-a", "body-c")
        self.assertEqual([k for k, _ in b_sees], expected)
        self.assertEqual(len(set(i for _, i in b_sees)), 3)

    # 6: idle does not grow -----------------------------------------------------
    def test_idle_counts_do_not_grow(self):
        counts = []
        for _ in range(10):
            self.colony.tick_all()
            counts.append(tuple(b.stream.count_events() for b in self.colony.bodies.values()))
        self.assertEqual(len(set(counts[3:])), 1, counts)

    def test_idle_while_c_absent_with_reads_does_not_grow(self):
        self._ab(3)
        shutil.rmtree(self.c_segments)
        self._ab(3)
        counts = []
        for _ in range(6):
            EventStream(self.c_stream).count_events()
            self._ab(1)
            counts.append((self.a.stream.count_events(), self.b.stream.count_events()))
        self.assertEqual(len(set(counts)), 1, counts)
        self.assertFalse(self.c_segments.exists())

    # 7: intake once ----------------------------------------------------------
    def test_intake_once(self):
        self._ab(2)
        self.a.offer_work("w31", action="observe")
        self._ab(2)
        shutil.rmtree(self.c_segments)
        self._ab(2)
        self.b.discard_peer_cursors()
        self._ab(2)
        intakes = [e for e, _, _ in self.b.stream.iter_events()
                   if e.kind == WORK_INTAKE_KIND and e.payload.get("work_id") == "w31"]
        self.assertEqual(len(intakes), 1)

    # 8: authorization unknown denies -----------------------------------------
    def test_authorization_unknown_denies(self):
        shutil.rmtree(self.c_segments)
        self._ab(2)
        self.b.set_own_gear(4, source="local")
        self.b.enqueue({"id": "s1", "action": "shell", "claimed_gear": 4})
        r = self.b.tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["decision"]["allowed"])
        self.assertIsNone(r["decision"]["server_gear"])
        self.assertFalse(r["fenced"])
        self.assertFalse(self.c_segments.exists())


if __name__ == "__main__":
    unittest.main()
