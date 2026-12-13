"""Slice 33: the result flows back (work out, result back; not reconciliation).

Receiver: after deciding on an item of origin peer_work_intake, appends work.result to
its own stream (outcome done / denied, work_id, from_peer = sender, deny reason).
Sender: reading the receiver's tail, appends work.result.seen to its own stream once
per result event; the dedup memory is the sender's own stream, not the peer cursor.
A result is not an authorization. No observation echo of work.result.seen.
"""

from __future__ import annotations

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

from unittest import mock  # noqa: E402

from prigogine.body_loop import BodyLoop  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import (  # noqa: E402
    LocalBody,
    LocalColony,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    WORK_INTAKE_KIND,
    WORK_RESULT_KIND,
    WORK_RESULT_SEEN_KIND,
)


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _results(body, wid=None):
    out = _events(body.stream, WORK_RESULT_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    return out


def _seen(body, wid=None, result_peer=None):
    out = _events(body.stream, WORK_RESULT_SEEN_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    if result_peer is not None:
        out = [e for e in out if e.payload.get("result_peer_id") == result_peer]
    return out


def _counts(colony):
    return {bid: b.stream.count_events() for bid, b in colony.bodies.items()}


class ResultFlowsBackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")
        self.c = self.colony.body("body-c")

    def tearDown(self):
        self.tmp.cleanup()

    # 1: A offers, B unbound -> denies; B has work.result denied; A sees once ----
    def test_denied_result_flows_back_to_sender_once(self):
        self.a.offer_work("w1", action="shell", claimed_gear=4)
        rb = self.b.tick()
        self.assertEqual(rb["status"], "denied")
        self.assertFalse(rb["fenced"])
        res = _results(self.b, "w1")
        self.assertEqual(len(res), 1)
        p = res[0].payload
        self.assertEqual(p["outcome"], "denied")
        self.assertEqual(p["from_peer"], "body-a")
        self.assertEqual(p["deny_reason"], "unknown_or_missing_server_gear")
        self.assertIs(p["result_is_authorization"], False)
        # A's next round recognizes it in A's own stream
        ra = self.a.tick()
        self.assertFalse(ra["fenced"])
        seen = _seen(self.a, "w1", "body-b")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].payload["outcome"], "denied")
        self.assertEqual(seen[0].payload["deny_reason"], "unknown_or_missing_server_gear")
        self.assertEqual(seen[0].payload["result_event_id"], res[0].event_id)
        # B did not write into A's stream; A's recognition is A's own record
        self.assertEqual(_seen(self.b), [])

    # 3: cursor deleted at sender -> no duplicate work.result.seen -------------
    def test_sender_cursor_deleted_no_duplicate_seen(self):
        self.a.offer_work("w2", action="shell")
        self.b.tick()
        self.a.tick()
        self.assertEqual(len(_seen(self.a, "w2", "body-b")), 1)
        for _ in range(3):
            self.a.discard_peer_cursors()
            self.assertFalse(self.a.peer_cursors_path.exists())
            self.a.tick()
            self.assertEqual(len(_seen(self.a, "w2", "body-b")), 1)

    # 4: sender absent while receiver decides: receiver continues, result kept --
    def test_sender_absent_result_kept_then_seen_once(self):
        self.a.offer_work("w3", action="shell")
        self.b.pull_peers()  # B intakes before A goes absent
        self.assertEqual(len(_events(self.b.stream, WORK_INTAKE_KIND)), 1)
        hidden = self.root / "_hidden-a-stream"
        shutil.move(str(self.root / "body-a" / "stream"), str(hidden))
        for _ in range(3):
            rb = self.b.tick()
            self.assertFalse(rb["fenced"])
        res = _results(self.b, "w3")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "denied")
        self.assertIn(PEER_ABSENT_KIND, [e.kind for e in _events(self.b.stream)
                                          if e.payload.get("peer_id") == "body-a"])
        # A returns with its stream intact
        shutil.move(str(hidden), str(self.root / "body-a" / "stream"))
        ra = self.a.tick()
        self.assertFalse(ra["fenced"])
        self.assertEqual(len(_seen(self.a, "w3", "body-b")), 1)
        self.a.discard_peer_cursors()
        self.a.tick()
        self.assertEqual(len(_seen(self.a, "w3", "body-b")), 1)

    # 4b: receiver absent after recording result: sender continues, result kept -
    def test_receiver_absent_after_result_sender_continues_result_kept(self):
        self.a.offer_work("w4", action="shell")
        self.b.tick()
        self.assertEqual(len(_results(self.b, "w4")), 1)
        hidden = self.root / "_hidden-b-stream"
        shutil.move(str(self.root / "body-b" / "stream"), str(hidden))
        for _ in range(3):
            ra = self.a.tick()
            self.assertFalse(ra["fenced"])
        self.assertEqual(_seen(self.a, "w4"), [])
        shutil.move(str(hidden), str(self.root / "body-b" / "stream"))
        self.a.tick()
        self.assertEqual(len(_seen(self.a, "w4", "body-b")), 1)
        self.assertEqual(len(_results(self.b, "w4")), 1)

    # local ordinary upstream item: no work.result -----------------------------
    def test_local_upstream_item_gets_no_work_result(self):
        self.b.enqueue({"id": "local-1", "action": "shell"})
        r = self.b.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(_results(self.b), [])
        self.assertNotIn("work_result_recorded", r)

    # echo: work.result.seen is not re-observed; work.result is not an offer ----
    def test_no_echo_of_result_seen_and_result_not_intaken(self):
        self.a.offer_work("w5", action="shell")
        for _ in range(6):
            self.colony.tick_all()
            for body in (self.a, self.b, self.c):
                body.discard_peer_cursors()
        for body in (self.a, self.b, self.c):
            echoed = [e for e in _events(body.stream, PEER_OBSERVED_KIND)
                      if e.payload.get("peer_kind") == WORK_RESULT_SEEN_KIND]
            self.assertEqual(echoed, [], body.body_id)
        # broadcast offer: B and C each intake once; each writes one result
        self.assertEqual(len(_events(self.b.stream, WORK_INTAKE_KIND)), 1)
        self.assertEqual(len(_events(self.c.stream, WORK_INTAKE_KIND)), 1)
        self.assertEqual(len(_results(self.b, "w5")), 1)
        self.assertEqual(len(_results(self.c, "w5")), 1)
        # sender A recognizes each receiver's result once
        self.assertEqual(len(_seen(self.a, "w5", "body-b")), 1)
        self.assertEqual(len(_seen(self.a, "w5", "body-c")), 1)
        # a result in B's stream does not make C (or A) intake it as an offer
        for body in (self.a, self.b, self.c):
            intakes = _events(body.stream, WORK_INTAKE_KIND)
            self.assertTrue(all(e.payload.get("work_id") == "w5" for e in intakes))
            self.assertLessEqual(len(intakes), 1)

    # third body does not claim a result addressed to A ------------------------
    def test_result_only_recognized_by_sender(self):
        # make C not a receiver: C offers nothing; A offers; B receives
        self.a.offer_work("w6", action="shell")
        for _ in range(4):
            self.b.tick()
            self.c.tick()
        b_res = _results(self.b, "w6")
        self.assertEqual(len(b_res), 1)
        # C read B's tail including B's result, but C is not the sender
        c_seen_from_b = _seen(self.c, "w6", "body-b")
        self.assertEqual(c_seen_from_b, [])

    # 5: three bodies idle after a full round trip: no per-round growth --------
    def test_three_bodies_idle_after_result_flow_no_growth(self):
        self.a.offer_work("w7", action="observe")
        counts = []
        for _ in range(12):
            self.colony.tick_all()
            counts.append(_counts(self.colony))
        for bid in self.colony.bodies:
            later = [c[bid] for c in counts[4:]]
            self.assertEqual(len(set(later)), 1, (bid, counts))
        self.assertEqual(len(_seen(self.a, "w7", "body-b")), 1)
        self.assertEqual(len(_seen(self.a, "w7", "body-c")), 1)


class ResultFlowsBackAuditedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root / "colony")

    def tearDown(self):
        self.tmp.cleanup()

    # 2: B bound, server gear sufficient -> done; A recognizes once ------------
    def test_done_result_flows_back_once(self):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch

        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        d, ap = make_chain("s33_done")
        b.bind_audit(AuditedGearDecider(ap))
        _server_switch(d, ap, 4)

        a.offer_work("w8", action="shell", claimed_gear=1)
        rb = b.tick()
        self.assertEqual(rb["status"], "ok")
        res = _results(b, "w8")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "done")
        self.assertEqual(res[0].payload["from_peer"], "body-a")
        self.assertNotIn("deny_reason", res[0].payload)
        # gear in the result is only a claim
        self.assertEqual(res[0].payload["server_gear_claim"], 4)
        self.assertTrue(res[0].payload["gear_is_claim"])

        a.tick()
        seen = _seen(a, "w8", "body-b")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].payload["outcome"], "done")
        self.assertEqual(seen[0].payload["result_gear_claim"], 4)
        self.assertTrue(seen[0].payload["gear_is_claim"])
        a.discard_peer_cursors()
        a.tick()
        self.assertEqual(len(_seen(a, "w8", "body-b")), 1)
        # the result's gear did not become an authorization for A (A unbound -> unknown)
        a.enqueue({"id": "a-local", "action": "shell"})
        ra = a.loop.tick()
        self.assertEqual(ra["status"], "denied")
        self.assertIsNone(ra["server_gear"])

    def test_bound_server_gear_too_low_denied_result(self):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch

        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        d, ap = make_chain("s33_low")
        b.bind_audit(AuditedGearDecider(ap))
        _server_switch(d, ap, 2)
        a.offer_work("w9", action="shell", claimed_gear=4)
        b.tick()
        res = _results(b, "w9")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "denied")
        self.assertEqual(res[0].payload["deny_reason"], "server_gear_below_required")
        a.tick()
        self.assertEqual(len(_seen(a, "w9", "body-b")), 1)


class ResultSeenMemoryEdges(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def test_restarted_sender_object_cursor_deleted_sees_once(self):
        self.a.offer_work("e1", action="shell")
        self.b.tick()
        self.a.tick()
        self.assertEqual(len(_events(self.a.stream, WORK_RESULT_SEEN_KIND)), 1)
        self.a.discard_peer_cursors()
        # a fresh LocalBody on the same root: no in-memory state carried over
        a2 = LocalBody(root=self.root / "body-a", body_id="body-a", peers=list(self.a.peers))
        for _ in range(3):
            a2.discard_peer_cursors()
            r = a2.tick()
            self.assertFalse(r["fenced"])
        self.assertEqual(len(_events(self.a.stream, WORK_RESULT_SEEN_KIND)), 1)

    def test_failed_seen_append_is_retried_next_pull(self):
        self.a.offer_work("e2", action="shell")
        self.b.tick()
        self.assertEqual(len(_events(self.b.stream, WORK_RESULT_KIND)), 1)
        real_append = EventStream.append

        def flaky(stream, kind, payload=None):
            if kind == WORK_RESULT_SEEN_KIND and stream.root == self.a.stream.root:
                raise OSError("simulated append failure")
            return real_append(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            ra = self.a.tick()
        self.assertFalse(ra["fenced"])
        self.assertEqual(len(_events(self.a.stream, WORK_RESULT_SEEN_KIND)), 0)
        self.assertTrue(any(p.get("result_seen_error") for p in ra["peers"]))
        self.a.tick()
        self.assertEqual(len(_events(self.a.stream, WORK_RESULT_SEEN_KIND)), 1)
        self.a.discard_peer_cursors()
        self.a.tick()
        self.assertEqual(len(_events(self.a.stream, WORK_RESULT_SEEN_KIND)), 1)

    def test_result_naming_offer_from_body_is_recognized(self):
        # B's stream carries a result whose from_peer is someone else but whose offer
        # named body-a as from_body -> addressed to A.
        self.b.stream.append(WORK_RESULT_KIND, {
            "work_id": "e3", "outcome": "done", "from_peer": "body-x",
            "offer_from_body": "body-a", "body_id": "body-b"})
        self.a.tick()
        seen = _events(self.a.stream, WORK_RESULT_SEEN_KIND)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].payload["work_id"], "e3")

    def test_peer_result_is_never_intaken_as_offer(self):
        self.b.stream.append(WORK_RESULT_KIND, {
            "work_id": "e4", "outcome": "denied", "from_peer": "body-a",
            "kind": "work.offer", "body_id": "body-b"})
        self.b.stream.append(WORK_RESULT_SEEN_KIND, {
            "work_id": "e5", "result_peer_id": "body-c", "result_event_id": "x",
            "kind": "work.offer"})
        for _ in range(2):
            self.a.pull_peers()
        self.assertEqual(_events(self.a.stream, WORK_INTAKE_KIND), [])


class ResultUnrecordedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root / "colony")

    def tearDown(self):
        self.tmp.cleanup()

    def test_allowed_but_completion_not_recorded_is_not_done(self):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch

        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        d, ap = make_chain("s33_unrec")
        b.bind_audit(AuditedGearDecider(ap))
        b.loop.audit_results = True
        _server_switch(d, ap, 4)
        a.offer_work("u1", action="shell")
        b.pull_peers()
        with mock.patch.object(BodyLoop, "_audited_results", return_value={
                "status": "result_unrecorded",
                "reason": "authorized_result_not_recorded", "fenced": False}):
            rb = b.loop.tick()
        self.assertEqual(rb["status"], "result_unrecorded")
        self.assertEqual(_events(b.stream, WORK_RESULT_KIND), [])



if __name__ == "__main__":
    unittest.main()
