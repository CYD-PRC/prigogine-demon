"""Slice 29: absence edges. The stream records a change of absence (begin / end),
not every idle tick. Memory of "already absent" is this body's own stream.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.absence_edges import (  # noqa: E402
    AbsenceEdgeMemory,
    PEER_PRESENT_KIND,
    UPSTREAM_PRESENT_KIND,
)
from prigogine.body_loop import BodyLoop, FileUpstream  # noqa: E402
from prigogine.derived_state import DerivedState  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import (  # noqa: E402
    LocalColony,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    WORK_INTAKE_KIND,
)


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _kinds(stream):
    return [e.kind for e, _, _ in stream.iter_events()]


def _peer(r, pid):
    return [p for p in r["peers"] if p["peer_id"] == pid][0]


class AbsenceEdgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _single(self):
        stream = EventStream(self.root / "single" / "stream")
        state = DerivedState(self.root / "single" / "cp.json")
        spool = self.root / "single" / "spool.jsonl"
        return stream, BodyLoop(stream, state, FileUpstream(spool)), spool

    # 1: idle 10 rounds -> one upstream.absent --------------------------
    def test_idle_10_rounds_one_upstream_absent(self):
        stream, loop, _ = self._single()
        results = loop.run(10)
        for r in results:
            self.assertEqual((r["status"], r["reason"], r["fenced"]),
                             ("continue", "upstream_absent", False))
        self.assertEqual(len(_events(stream, "upstream.absent")), 1)
        self.assertTrue(results[0]["absence_edge_recorded"])
        self.assertTrue(all(not r["absence_edge_recorded"] for r in results[1:]))
        self.assertEqual(stream.count_events(), 1)

    # 2: recovery -> upstream.present, idle again -> another absent --------
    def test_upstream_recovery_present_then_absent_again(self):
        stream, loop, spool = self._single()
        loop.run(5)
        spool.write_text(json.dumps({"id": "u1", "action": "observe"}) + "\n", encoding="utf-8")
        r = loop.tick()
        self.assertEqual(r["status"], "denied")  # no cross-check: unknown -> deny
        kinds = _kinds(stream)
        self.assertEqual(kinds[0], "upstream.absent")
        self.assertEqual(kinds[1], UPSTREAM_PRESENT_KIND)
        self.assertIn("auth.decision", kinds[2:])
        loop.run(5)
        self.assertEqual(len(_events(stream, "upstream.absent")), 2)
        self.assertEqual(len(_events(stream, UPSTREAM_PRESENT_KIND)), 1)
        # order: absent, present, ..., absent
        k = [x for x in _kinds(stream) if x in ("upstream.absent", UPSTREAM_PRESENT_KIND)]
        self.assertEqual(k, ["upstream.absent", UPSTREAM_PRESENT_KIND, "upstream.absent"])

    def test_work_without_prior_absence_writes_no_present(self):
        stream, loop, spool = self._single()
        spool.write_text(json.dumps({"id": "u0", "action": "observe"}) + "\n", encoding="utf-8")
        loop.tick()
        self.assertEqual(len(_events(stream, UPSTREAM_PRESENT_KIND)), 0)

    # 3: peer continuously absent -> one peer.absent; back -> peer.present --
    def test_peer_absent_edge_once_and_present_on_return(self):
        colony = LocalColony.create(self.root / "colony")
        c_stream = self.root / "colony" / "body-c" / "stream"
        a = colony.body("body-a")
        shutil.rmtree(c_stream)
        for _ in range(6):
            ra = a.tick()
            pc = _peer(ra, "body-c")
            self.assertEqual(pc["reason"], "peer_absent")
            self.assertFalse(pc["fenced"])
            self.assertFalse(ra["fenced"])
        own_absent = [e for e in _events(a.stream, PEER_ABSENT_KIND)
                      if e.payload.get("peer_id") == "body-c"]
        self.assertEqual(len(own_absent), 1)
        self.assertEqual(len(_events(a.stream, PEER_PRESENT_KIND)), 0)
        # c comes back: slice 31, only c's own append restores its store.
        colony.body("body-c").stream.append("c.own", {"by": "body-c"})
        for _ in range(4):
            ra = a.tick()
            self.assertEqual(_peer(ra, "body-c")["status"], "ok")
        present = [e for e in _events(a.stream, PEER_PRESENT_KIND)
                   if e.payload.get("peer_id") == "body-c"]
        self.assertEqual(len(present), 1)
        # c leaves again -> a new absence edge
        shutil.rmtree(c_stream)
        for _ in range(3):
            a.tick()
        own_absent = [e for e in _events(a.stream, PEER_ABSENT_KIND)
                      if e.payload.get("peer_id") == "body-c"]
        self.assertEqual(len(own_absent), 2)
        seq = [e.kind for e, _, _ in a.stream.iter_events()
               if e.kind in (PEER_ABSENT_KIND, PEER_PRESENT_KIND)
               and e.payload.get("peer_id") == "body-c"]
        self.assertEqual(seq, [PEER_ABSENT_KIND, PEER_PRESENT_KIND, PEER_ABSENT_KIND])

    # 4: three bodies idle many rounds -> no per-round growth after settling --
    def test_three_bodies_idle_event_counts_stop_growing(self):
        colony = LocalColony.create(self.root / "colony")
        counts = []
        for _ in range(12):
            colony.tick_all()
            counts.append({bid: b.stream.count_events() for bid, b in colony.bodies.items()})
        for bid in colony.bodies:
            later = [c[bid] for c in counts[3:]]
            self.assertEqual(len(set(later)), 1, (bid, counts))
        for b in colony.bodies.values():
            self.assertEqual(len(_events(b.stream, "upstream.absent")), 1)
            self.assertEqual(len(_events(b.stream, PEER_ABSENT_KIND)), 0)

    # 5: intake still once, even across absence edges ---------------------
    def test_intake_still_once_across_absence_edges(self):
        colony = LocalColony.create(self.root / "colony")
        a = colony.body("body-a")
        b = colony.body("body-b")
        for _ in range(3):
            colony.tick_all()  # idle: absence edges settle
        a.offer_work("w29", action="observe")
        for _ in range(3):
            colony.tick_all()
        b.discard_peer_cursors()
        for _ in range(3):
            colony.tick_all()
        for body in (b, colony.body("body-c")):
            intakes = [e for e in _events(body.stream, WORK_INTAKE_KIND)
                       if e.payload.get("work_id") == "w29"]
            self.assertEqual(len(intakes), 1, body.body_id)

    # 6: edge memory is the own stream: deleting it loses the memory --------
    def test_memory_is_own_stream_deleted_stream_records_new_edge(self):
        stream, loop, _ = self._single()
        loop.run(3)
        self.assertEqual(len(_events(stream, "upstream.absent")), 1)
        shutil.rmtree(self.root / "single" / "stream")
        stream2 = EventStream(self.root / "single" / "stream")
        loop.stream = stream2
        loop.run(3)
        # accepted: memory lost with own stream -> one new edge, not per tick
        self.assertEqual(len(_events(stream2, "upstream.absent")), 1)

    def test_peer_cursor_deleted_does_not_change_edge_memory(self):
        colony = LocalColony.create(self.root / "colony")
        a = colony.body("body-a")
        shutil.rmtree(self.root / "colony" / "body-c" / "stream")
        for _ in range(3):
            a.tick()
            a.discard_peer_cursors()
        own_absent = [e for e in _events(a.stream, PEER_ABSENT_KIND)
                      if e.payload.get("peer_id") == "body-c"]
        self.assertEqual(len(own_absent), 1)

    # 7: observations of peers are not this body's own edges -----------------
    def test_peer_observed_is_not_own_edge_memory(self):
        stream = EventStream(self.root / "obs" / "stream")
        stream.append(PEER_OBSERVED_KIND, {"peer_id": "body-b", "peer_event_id": "e1",
                                           "peer_kind": "upstream.absent"})
        stream.append(PEER_OBSERVED_KIND, {"peer_id": "body-b", "peer_event_id": "e2",
                                           "peer_kind": PEER_ABSENT_KIND})
        mem = AbsenceEdgeMemory(stream)
        self.assertIsNone(mem.upstream)
        self.assertFalse(mem.peer_is_absent("body-b"))

    # 8: authorization unchanged: unknown still denies, gear.set is a claim ---
    def test_authorization_unchanged_unknown_denies_after_idle(self):
        colony = LocalColony.create(self.root / "colony")
        a = colony.body("body-a")
        for _ in range(3):
            a.tick()
        a.set_own_gear(4, source="local")
        a.enqueue({"id": "s1", "action": "shell", "claimed_gear": 4})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["decision"]["allowed"])
        self.assertIsNone(r["decision"]["server_gear"])
        self.assertFalse(r["fenced"])
        # upstream present after absence edge -> recovery recorded, still denied
        self.assertEqual(len(_events(a.stream, UPSTREAM_PRESENT_KIND)), 1)


if __name__ == "__main__":
    unittest.main()
