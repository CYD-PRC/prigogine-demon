"""Slice 37: an unconfirmable orphan gets an explicit outcome "unconfirmable".

Slice 36 skipped an orphan whose audit decision may be an item-less legacy record, so the
sender waited forever. Now recovery appends one own-stream work.result with outcome
"unconfirmable": no second decision, no audit write, no claim of done / denied /
authorized. Written exactly once (across ticks, fresh LocalBody, and a failed append,
which is retried next tick). The sender records work.result.seen once with that outcome,
does not re-offer, and the result authorizes nobody.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.local_bodies import LocalColony  # noqa: E402
from tests.test_pulled_gets_outcome import (  # noqa: E402
    _events, _results, _seen, _audit_count, _pull_only, _fail_results,
)
from tests.test_legacy_undecidable import _audit_events, _audit_signature  # noqa: E402


class UnconfirmableOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "colony"
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, name, gear=4):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        d, ap = make_chain(name)
        self.dec = AuditedGearDecider(ap)
        self.b.bind_audit(self.dec)
        _server_switch(d, ap, gear)
        return ap

    def _legacy_decision(self, action="shell"):
        r = self.dec.decide_from_chain(action=action, body_id="body-b")
        assert r.audit_recorded
        return r.audit_event_id

    def _orphan(self, wid, action="shell"):
        self.a.offer_work(wid, action=action)
        self.b.pull_peers()
        _pull_only(self.b)
        return self._legacy_decision(action)

    def _fresh_b(self, ap):
        from audited_decision import AuditedGearDecider
        fresh = LocalColony.create(self.root).body("body-b")
        fresh.bind_audit(AuditedGearDecider(ap))
        return fresh

    def _assert_unconfirmable(self, payload, wid, sender="body-a"):
        self.assertEqual(payload["work_id"], wid)
        self.assertEqual(payload["outcome"], "unconfirmable")
        self.assertEqual(payload["from_peer"], sender)
        self.assertEqual(payload.get("offer_from_body"), sender)
        self.assertIs(payload["result_is_authorization"], False)
        self.assertIs(payload["recovered"], True)
        self.assertEqual(payload["recovery"], "unconfirmable")
        self.assertIs(payload["completion_recorded"], False)
        self.assertNotIn("authorized", payload)
        self.assertNotIn("deny_reason", payload)
        self.assertIsNone(payload.get("decision_event_id"))
        self.assertNotIn(payload["outcome"], ("done", "denied"))

    # --- receiver --------------------------------------------------------

    def test_one_unconfirmable_result_no_second_decision_no_audit_write(self):
        ap = self._bind("s37_one")
        legacy = self._orphan("u1")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        wd_n = _audit_count(ap, "WORK_DONE")
        sig = _audit_signature(ap)
        own_auth = len(_events(self.b.stream, "auth.decision"))

        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "recovered")
        self.assertEqual(rb["recovery"]["outcome"], "unconfirmable")
        res = _results(self.b, "u1")
        self.assertEqual(len(res), 1)
        self._assert_unconfirmable(res[0].payload, "u1")
        self.assertEqual(res[0].payload["legacy_event_id"], legacy)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_count(ap, "WORK_DONE"), wd_n)
        self.assertEqual(_audit_signature(ap), sig)
        self.assertEqual(len(_events(self.b.stream, "auth.decision")), own_auth)
        self.assertEqual(_events(self.b.stream, "work.done"), [])
        self.assertFalse(rb["fenced"])

    def test_not_repeated_across_ticks_or_fresh_localbody(self):
        ap = self._bind("s37_once")
        self._orphan("u2")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        for _ in range(6):
            self.b.tick()
        self.assertEqual(len(_results(self.b, "u2")), 1)
        fresh = self._fresh_b(ap)
        for _ in range(5):
            fresh.tick()
        self.assertEqual(len(_results(fresh, "u2")), 1)
        self.assertEqual(len(_events(fresh.stream, "work.recovery.skipped")), 1)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_failed_result_append_is_retried_next_tick_not_fenced(self):
        ap = self._bind("s37_fail")
        self._orphan("u3")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        with _fail_results(self.b, times=1):
            rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "result_failed")
        self.assertFalse(rb["fenced"])
        self.assertEqual(_results(self.b, "u3"), [])
        # a fresh object in between (memory lost) still retries and writes exactly one
        fresh = self._fresh_b(ap)
        for _ in range(4):
            fresh.tick()
        res = _results(fresh, "u3")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "unconfirmable")
        self.assertEqual(len(_events(fresh.stream, "work.recovery.skipped")), 1)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_slice36_skipped_note_already_present_is_not_duplicated(self):
        ap = self._bind("s37_note")
        self._orphan("u4")
        legacy_note_id = None
        self.b.stream.append("work.recovery.skipped", {
            "body_id": "body-b", "work_id": "u4",
            "reason": "legacy_itemless_audit_record_after_pull",
            "legacy_event_id": legacy_note_id, "decided": False,
            "result_is_authorization": False,
        })
        self.b.tick()
        self.assertEqual(len(_results(self.b, "u4")), 1)
        self.assertEqual(len(_events(self.b.stream, "work.recovery.skipped")), 1)

    # --- sender ------------------------------------------------------------

    def test_sender_records_unconfirmable_once_and_does_not_reoffer(self):
        ap = self._bind("s37_sender")
        self._orphan("u5")
        self.b.tick()
        offers_before = len(_events(self.a.stream, "work.offer"))
        for _ in range(4):
            self.colony.tick_all()
        seen = _seen(self.a, "u5")
        self.assertEqual(len(seen), 1)
        p = seen[0].payload
        self.assertEqual(p["outcome"], "unconfirmable")
        self.assertIs(p["result_is_authorization"], False)
        self.assertIs(p.get("recovered"), True)
        self.assertNotIn("deny_reason", p)
        self.assertNotIn("authorized", p)
        self.assertEqual(len(_events(self.a.stream, "work.offer")), offers_before)
        # sender does not take it in again, receiver does not pull/decide it again
        self.assertEqual(len(_events(self.b.stream, "work.pulled")), 1)
        self.assertEqual(len(_results(self.b, "u5")), 1)
        # restarted sender object, peer cursor dropped: still once
        self.a.discard_peer_cursors()
        fresh_a = LocalColony.create(self.root).body("body-a")
        for _ in range(3):
            fresh_a.tick()
        self.assertEqual(len(_seen(fresh_a, "u5")), 1)
        self.assertEqual(len(_events(fresh_a.stream, "work.offer")), offers_before)

    def test_result_authorizes_nobody(self):
        from prigogine.gears import decide_authorization
        ap = self._bind("s37_auth")
        self._orphan("u6")
        self.b.tick()
        res = _results(self.b, "u6")[0].payload
        # a result carrying a gear claim at the top of the scale is still only a claim
        forged = dict(res, server_gear_claim=6, server_gear=6, authorized=True)
        # unknown server gear denies even if the result claims gear 6
        dec = decide_authorization(action="shell", server_gear=None, claimed_gear=6)
        self.assertFalse(dec.allowed)
        self.assertIs(forged["result_is_authorization"], False)
        # feeding the result to a body as upstream work never turns into a grant
        self.a.enqueue(forged)
        ra = self.a.tick()
        self.assertNotEqual(ra.get("status"), "ok")
        # sender never wrote anything treating it as a grant
        self.a.tick()
        for e in _events(self.a.stream):
            if isinstance(e.payload, dict) and e.payload.get("work_id") == "u6":
                self.assertIsNot(e.payload.get("allowed"), True)
                self.assertNotEqual(e.kind, "work.done")

    def test_idle_after_unconfirmable_result_does_not_grow(self):
        self._bind("s37_idle")
        self._orphan("u7")
        for _ in range(4):
            self.colony.tick_all()
        before = {k: v.stream.count_events() for k, v in self.colony.bodies.items()}
        for _ in range(6):
            self.colony.tick_all()
        self.assertEqual({k: v.stream.count_events() for k, v in self.colony.bodies.items()}, before)


if __name__ == "__main__":
    unittest.main()
