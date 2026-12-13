"""Slice 32: an empty segments dir (no segment-*.jsonl) is absence, not presence.

Presence means there is a stream that can flow. A directory with no segment file
carries no stream. A newborn body has an empty segment-000001.jsonl from
create_store, so it is present with an empty tail. Read-only paths create nothing.
Slice 30/31 behaviour is kept: second absence observable, idle does not grow,
intake once, authorization unknown denies, no fence.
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
    PeerAbsent,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    WORK_INTAKE_KIND,
    iter_peer_events,
    list_peer_segment_paths,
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


class EmptyDirIsAbsenceTests(unittest.TestCase):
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

    def _drop_c_segment_files(self):
        for p in self.c_segments.iterdir():
            if p.is_file() and p.name.startswith("segment-"):
                p.unlink()
        self.assertTrue(self.c_segments.is_dir())
        self.assertEqual([p for p in self.c_segments.iterdir()
                          if p.name.startswith("segment-")], [])

    # 1: listing: empty dir -> PeerAbsent; missing dir -> PeerAbsent ------------
    def test_listing_empty_dir_raises_peer_absent_and_creates_nothing(self):
        self._drop_c_segment_files()
        before = sorted(p.name for p in self.c_stream.iterdir())
        with self.assertRaises(PeerAbsent):
            list_peer_segment_paths(self.c_stream)
        with self.assertRaises(PeerAbsent):
            list(iter_peer_events(self.c_stream))
        self.assertTrue(self.c_segments.is_dir())
        self.assertEqual(list(self.c_segments.iterdir()), [])
        self.assertEqual(sorted(p.name for p in self.c_stream.iterdir()), before)
        shutil.rmtree(self.c_segments)
        with self.assertRaises(PeerAbsent):
            list_peer_segment_paths(self.c_stream)
        self.assertFalse(self.c_segments.exists())

    # 2: newborn colony: empty first segment -> peers present ------------------
    def test_newborn_colony_peers_are_present(self):
        for bid in ("body-a", "body-b", "body-c"):
            seg = self.root / bid / "stream" / "segments"
            self.assertEqual([p.name for p in seg.iterdir()], ["segment-000001.jsonl"])
        self.colony.tick_all()
        self.colony.tick_all()
        for body in (self.a, self.b, self.c):
            for other in ("body-a", "body-b", "body-c"):
                if other == body.body_id:
                    continue
                self.assertNotIn(PEER_ABSENT_KIND, _own_peer_edges(body, other),
                                 (body.body_id, other))

    # 3: c segment files deleted, empty dir left -> a, b record peer.absent ----
    def test_empty_dir_is_absence_for_peers(self):
        self._ab(3)
        self._drop_c_segment_files()
        self._ab(5)
        self.assertTrue(self.c_segments.is_dir())
        self.assertEqual(list(self.c_segments.iterdir()), [])  # reads created nothing
        for body in (self.a, self.b):
            self.assertEqual(_own_peer_edges(body, "body-c"), [PEER_ABSENT_KIND], body.body_id)

    # 4: c appends itself -> recovery -----------------------------------------
    def test_c_own_append_recovers_from_empty_dir(self):
        self._ab(3)
        self._drop_c_segment_files()
        self._ab(3)
        self.c.stream.append("c.own", {"by": "body-c"})
        self._ab(3)
        for body in (self.a, self.b):
            self.assertEqual(_own_peer_edges(body, "body-c"),
                             [PEER_ABSENT_KIND, PEER_PRESENT_KIND], body.body_id)

    # 5: second absence (empty dir) still observed by b -----------------------
    def test_second_absence_empty_dir_observed(self):
        self._ab(3)
        self._drop_c_segment_files()
        self._ab(3)
        self.c.stream.append("c.own", {"n": 1})
        self._ab(3)
        self._drop_c_segment_files()
        self._ab(3)
        expected = [PEER_ABSENT_KIND, PEER_PRESENT_KIND, PEER_ABSENT_KIND]
        self.assertEqual(_own_peer_edges(self.a, "body-c"), expected)
        b_sees = _observed_edges_from(self.b, "body-a", "body-c")
        self.assertEqual([k for k, _ in b_sees], expected)
        self.assertEqual(len(set(i for _, i in b_sees)), 3)

    # 6: idle while c's empty dir sits there does not grow --------------------
    def test_idle_with_empty_dir_does_not_grow(self):
        self._ab(3)
        self._drop_c_segment_files()
        self._ab(3)
        counts = []
        for _ in range(6):
            EventStream(self.c_stream).count_events()
            self._ab(1)
            counts.append((self.a.stream.count_events(), self.b.stream.count_events()))
        self.assertEqual(len(set(counts)), 1, counts)
        self.assertTrue(self.c_segments.is_dir())
        self.assertEqual(list(self.c_segments.iterdir()), [])

    # 7: intake once ----------------------------------------------------------
    def test_intake_once(self):
        self._ab(2)
        self.a.offer_work("w32", action="observe")
        self._ab(2)
        self._drop_c_segment_files()
        self._ab(2)
        self.b.discard_peer_cursors()
        self._ab(2)
        intakes = [e for e, _, _ in self.b.stream.iter_events()
                   if e.kind == WORK_INTAKE_KIND and e.payload.get("work_id") == "w32"]
        self.assertEqual(len(intakes), 1)

    # 8: authorization unknown denies, no fence -------------------------------
    def test_authorization_unknown_denies(self):
        self._drop_c_segment_files()
        self._ab(2)
        self.b.set_own_gear(4, source="local")
        self.b.enqueue({"id": "s1", "action": "shell", "claimed_gear": 4})
        r = self.b.tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["decision"]["allowed"])
        self.assertIsNone(r["decision"]["server_gear"])
        self.assertFalse(r["fenced"])


if __name__ == "__main__":
    unittest.main()
