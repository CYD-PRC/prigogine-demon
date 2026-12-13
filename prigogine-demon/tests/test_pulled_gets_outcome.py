"""Slice 35: a pulled peer item gets an outcome (recovery of "pulled, no result").

work.pulled recorded, but the decision never finished, or work.result could not be
appended, or the process died: the item is not decided twice (slice 34) but the sender
never heard back. Each tick, at most one such item is recovered from the receiver's own
stream: if its decision is already on record only the work.result is written (recovered);
if it never landed it is decided once now. No rewrite, no central ledger, no fence.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import LocalBody, LocalColony  # noqa: E402


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _results(body, wid=None):
    out = _events(body.stream, "work.result")
    return [e for e in out if wid is None or e.payload.get("work_id") == wid]


def _seen(body, wid=None, peer="body-b"):
    out = _events(body.stream, "work.result.seen")
    return [e for e in out if (wid is None or e.payload.get("work_id") == wid)
            and (peer is None or e.payload.get("result_peer_id") == peer)]


def _auth(body):
    return _events(body.stream, "auth.decision")


def _audit_count(ap, event_type):
    from streaming_chain import iter_segment_events, segment_paths
    n = 0
    for path in segment_paths(ap.seg_dir):
        for ev, _s, _e in iter_segment_events(path):
            if ev.get("event_type") == event_type:
                n += 1
    return n


def _fail_results(body, times=1):
    """Patch EventStream.append so the next `times` work.result appends on body fail."""
    real = EventStream.append
    left = {"n": times}

    def flaky(stream, kind, payload=None):
        if kind == "work.result" and stream.root == body.stream.root and left["n"] > 0:
            left["n"] -= 1
            raise OSError("simulated work.result failure")
        return real(stream, kind, payload)

    return mock.patch.object(EventStream, "append", flaky)


def _pull_only(body):
    """Simulate a kill right after work.pulled: take the head (work.pulled, spool drop),
    never decide it."""
    item, take = body.loop._take_from_upstream()
    assert take == "ready" and item is not None
    return item


class NoAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name))
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _counts(self):
        return {k: v.stream.count_events() for k, v in self.colony.bodies.items()}

    def test_killed_after_pulled_before_decision_is_decided_once(self):
        self.a.offer_work("k1", action="shell")
        self.b.pull_peers()
        _pull_only(self.b)
        self.assertEqual(len(_events(self.b.stream, "work.pulled")), 1)
        self.assertEqual(_auth(self.b), [])
        self.assertEqual(_results(self.b, "k1"), [])

        rb = self.b.tick()
        self.assertFalse(rb["fenced"])
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(_auth(self.b)), 1)
        res = _results(self.b, "k1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "denied")  # unknown gear -> deny
        self.assertTrue(res[0].payload["recovered"])
        self.assertFalse(res[0].payload["result_is_authorization"])

        self.a.tick()
        self.assertEqual(len(_seen(self.a, "k1")), 1)
        self.assertEqual(_seen(self.a, "k1")[0].payload["outcome"], "denied")
        self.assertTrue(_seen(self.a, "k1")[0].payload.get("recovered"))

        for _ in range(4):  # let every body finish observing the others first
            self.colony.tick_all()
        before = self._counts()
        for _ in range(6):
            self.colony.tick_all()
        self.assertEqual(self._counts(), before)
        self.assertEqual(len(_auth(self.b)), 1)
        self.assertEqual(len(_results(self.b, "k1")), 1)
        self.assertEqual(len(_seen(self.a, "k1")), 1)

    def test_killed_pulled_recovered_from_work_intake_when_pulled_has_no_item(self):
        # an old-style work.pulled (no item): the item is rebuilt from work.intake
        self.a.offer_work("k2", action="shell")
        self.b.pull_peers()
        self.b.spool_path.write_text("")
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "k2",
                                              "origin": "peer_work_intake"})
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(_auth(self.b)), 1)
        self.assertEqual(_auth(self.b)[0].payload["action"], "shell")
        self.assertEqual(len(_results(self.b, "k2")), 1)

    def test_pulled_with_nothing_known_about_the_item_is_not_guessed(self):
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "ghost",
                                              "origin": "peer_work_intake"})
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertEqual(_auth(self.b), [])
        self.assertEqual(_results(self.b), [])
        n = self.b.stream.count_events()
        for _ in range(4):
            self.b.tick()
        self.assertEqual(self.b.stream.count_events(), n)

    def test_decision_on_record_result_append_failed_only_result_is_added(self):
        self.a.offer_work("r1", action="shell")
        with _fail_results(self.b, times=1):
            rb = self.b.tick()
        self.assertEqual(rb["status"], "denied")
        self.assertFalse(rb["work_result_recorded"])
        self.assertNotIn("recovery", rb)  # the item just decided is not retried at once
        self.assertEqual(len(_auth(self.b)), 1)
        self.assertEqual(_results(self.b, "r1"), [])
        self.a.tick()
        self.assertEqual(_seen(self.a, "r1"), [])

        rb2 = self.b.tick()
        self.assertEqual(rb2["recovery"]["mode"], "result_only")
        self.assertEqual(len(_auth(self.b)), 1)  # no second decision
        res = _results(self.b, "r1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "denied")
        self.assertTrue(res[0].payload["recovered"])
        self.assertEqual(res[0].payload["recovery"], "result_only")
        self.assertEqual(res[0].payload["decision_event_id"], _auth(self.b)[0].event_id)
        self.a.tick()
        self.assertEqual(len(_seen(self.a, "r1")), 1)

        # nothing more, even with discardable caches thrown away
        n = self._counts()
        self.b.discard_peer_cursors()
        b2 = LocalBody(root=self.b.root, body_id="body-b", peers=list(self.b.peers))
        for _ in range(4):
            b2.tick()
            self.a.tick()
        self.assertEqual(self._counts(), n)
        self.assertEqual(len(_auth(self.b)), 1)

    def test_failed_recovery_is_retried_next_tick_not_fenced(self):
        self.a.offer_work("f1", action="shell")
        with _fail_results(self.b, times=2):
            self.b.tick()
            rb = self.b.tick()  # recovery's own append fails too
        self.assertEqual(rb["recovery"]["status"], "result_failed")
        self.assertFalse(rb["fenced"])
        self.assertEqual(_results(self.b, "f1"), [])
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "recovered")
        self.assertEqual(len(_results(self.b, "f1")), 1)
        self.assertEqual(len(_auth(self.b)), 1)

    def test_at_most_one_recovery_per_tick(self):
        for w in ("m1", "m2", "m3"):
            self.a.offer_work(w, action="shell")
        self.b.pull_peers()
        for _ in range(3):
            _pull_only(self.b)
        counts = []
        for _ in range(4):
            self.b.tick()
            counts.append(len(_results(self.b)))
        self.assertEqual(counts, [1, 2, 3, 3])
        self.assertEqual(len(_auth(self.b)), 3)

    def test_unverifiable_work_done_without_audit_is_not_turned_into_done(self):
        self.a.offer_work("x1", action="shell")
        self.b.pull_peers()
        _pull_only(self.b)
        self.b.stream.append("work.done", {"body_id": "body-b", "item_id": "x1",
                                           "work_id": "x1", "audit_event_id": "fake"})
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertEqual(_results(self.b, "x1"), [])
        self.assertEqual(_auth(self.b), [])

    def test_sender_local_items_get_no_recovery(self):
        self.b.enqueue({"id": "local-1", "action": "shell"})
        rb = self.b.tick()
        self.assertNotIn("recovery", rb)
        self.assertEqual(_results(self.b), [])


class AuditedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, name, gear, audit_results=False):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        d, ap = make_chain(name)
        self.b.bind_audit(AuditedGearDecider(ap))
        self.b.loop.audit_results = audit_results
        _server_switch(d, ap, gear)
        return ap

    def test_audited_done_result_failed_only_result_added(self):
        ap = self._bind("s35_done", 4)
        self.a.offer_work("d1", action="shell", claimed_gear=1)
        with _fail_results(self.b, times=1):
            rb = self.b.tick()
        self.assertEqual(rb["status"], "ok")
        self.assertEqual(_results(self.b, "d1"), [])
        auth_n = _audit_count(ap, "AUTH_DECISION")
        done_n = _audit_count(ap, "WORK_DONE")
        own_done = len(_events(self.b.stream, "work.done"))

        rb2 = self.b.tick()
        self.assertEqual(rb2["recovery"]["mode"], "result_only")
        res = _results(self.b, "d1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "done")
        self.assertTrue(res[0].payload["recovered"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_count(ap, "WORK_DONE"), done_n)
        self.assertEqual(len(_events(self.b.stream, "work.done")), own_done)
        # a gear in the result is only a claim
        self.assertEqual(res[0].payload["server_gear_claim"], 4)
        self.assertTrue(res[0].payload["gear_is_claim"])
        self.assertFalse(res[0].payload["result_is_authorization"])
        self.a.tick()
        seen = _seen(self.a, "d1")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].payload["outcome"], "done")
        self.assertTrue(seen[0].payload["gear_is_claim"])
        # the claimed gear in the result authorizes nobody (A is unbound -> unknown)
        self.a.enqueue({"id": "a-local", "action": "shell"})
        self.assertEqual(self.a.loop.tick()["status"], "denied")

        # many more ticks: nothing grows, nothing is decided or recorded again
        for _ in range(4):  # let peers finish observing A's local activity first
            self.colony.tick_all()
        n = {k: v.stream.count_events() for k, v in self.colony.bodies.items()}
        for _ in range(5):
            self.colony.tick_all()
        n2 = {k: v.stream.count_events() for k, v in self.colony.bodies.items()}
        self.assertEqual(n2, n)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_audit_results_mode_done_result_failed_only_result_added(self):
        ap = self._bind("s35_done_ar", 4, audit_results=True)
        self.a.offer_work("d2", action="shell")
        with _fail_results(self.b, times=1):
            rb = self.b.tick()
        self.assertEqual(rb["status"], "ok")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        done_n = _audit_count(ap, "WORK_DONE")
        poll_n = _audit_count(ap, "POLL_OK")
        self.assertEqual((done_n, poll_n), (1, 1))
        rb2 = self.b.tick()
        self.assertEqual(rb2["recovery"]["mode"], "result_only")
        self.assertEqual(_results(self.b, "d2")[0].payload["outcome"], "done")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_count(ap, "WORK_DONE"), done_n)
        self.assertEqual(_audit_count(ap, "POLL_OK"), poll_n)
        for _ in range(3):
            self.b.tick()
        self.assertEqual(len(_results(self.b, "d2")), 1)

    def test_audited_denial_on_record_result_failed_only_result_added(self):
        ap = self._bind("s35_low", 2)
        self.a.offer_work("n1", action="shell", claimed_gear=4)
        with _fail_results(self.b, times=1):
            self.b.tick()
        auth_n = _audit_count(ap, "AUTH_DECISION")
        self.assertEqual(auth_n, 1 + _audit_count_other(ap))
        rb2 = self.b.tick()
        self.assertEqual(rb2["recovery"]["mode"], "result_only")
        res = _results(self.b, "n1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "denied")
        self.assertEqual(res[0].payload["deny_reason"], "server_gear_below_required")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_audited_killed_before_decision_is_decided_once(self):
        ap = self._bind("s35_kill", 4)
        self.a.offer_work("q1", action="shell")
        self.b.pull_peers()
        _pull_only(self.b)
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)
        self.assertEqual(_results(self.b, "q1")[0].payload["outcome"], "done")
        for _ in range(4):
            self.b.tick()
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)
        self.assertEqual(len(_results(self.b, "q1")), 1)

    def test_authorized_but_completion_unrecorded_gets_unrecorded_never_done(self):
        import audited_decision
        ap = self._bind("s35_unrec", 4, audit_results=True)
        self.a.offer_work("u1", action="shell")
        failed = audited_decision.AuditRecord(False, "WORK_DONE", error="boom")
        with mock.patch.object(audited_decision, "record_followup", return_value=failed):
            rb = self.b.tick()
        self.assertEqual(rb["status"], "result_unrecorded")
        self.assertEqual(_results(self.b, "u1"), [])
        auth_n = _audit_count(ap, "AUTH_DECISION")

        rb2 = self.b.tick()
        self.assertEqual(rb2["recovery"]["mode"], "result_only")
        res = _results(self.b, "u1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "unrecorded")
        self.assertTrue(res[0].payload["authorized"])
        self.assertFalse(res[0].payload["completion_recorded"])
        self.assertTrue(res[0].payload["recovered"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_count(ap, "WORK_DONE"), 0)  # completion never invented
        self.a.tick()
        self.assertEqual(_seen(self.a, "u1")[0].payload["outcome"], "unrecorded")
        for _ in range(3):
            self.b.tick()
        self.assertEqual(len(_results(self.b, "u1")), 1)

    def test_audit_lookup_failure_is_not_a_reason_to_decide_again(self):
        ap = self._bind("s35_lookup", 4)
        self.a.offer_work("l1", action="shell")
        with _fail_results(self.b, times=1):
            self.b.tick()
        auth_n = _audit_count(ap, "AUTH_DECISION")
        with mock.patch("audited_decision.find_item_records", side_effect=OSError("io")):
            rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertEqual(_results(self.b, "l1"), [])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "recovered")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)


def _audit_count_other(ap):
    """AUTH_DECISION events that exist before any work (none for a fresh chain)."""
    return 0


if __name__ == "__main__":
    unittest.main()
