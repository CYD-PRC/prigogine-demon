"""Slice 38: an orphan whose item cannot be rebuilt gets an explicit outcome.

No work.pulled.item and no work.intake -> the item content is not rebuilt. Recovery then
looks only at records that do not need the content (own auth.decision denial by work_id,
own work.done, audit records by item_id). Already decided -> the real outcome
(denied / done / unrecorded). Otherwise, if work.pulled names the sender -> one explicit
outcome "item_unknown" (not done / denied / authorized, and not "unconfirmable", which
means "may already have been decided by an item-less legacy audit record"). Never guessed,
never decided, never written to the audit chain. If no sender is named, skip, with at most
one own-stream note.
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

from prigogine.local_bodies import LocalBody, LocalColony  # noqa: E402
from tests.test_pulled_gets_outcome import (  # noqa: E402
    _events, _results, _seen, _auth, _audit_count, _pull_only, _fail_results,
)
from tests.test_legacy_undecidable import _audit_signature  # noqa: E402


class ItemUnknownBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "colony"
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _orphan(self, wid, sender=True, **extra):
        """Old-style work.pulled: no item copy, and no work.intake for this id."""
        p = {"body_id": "body-b", "work_id": wid, "origin": "peer_work_intake"}
        if sender:
            p["from_peer"] = "body-a"
            p["offer_from_body"] = "body-a"
        p.update(extra)
        self.b.stream.append("work.pulled", p)
        self.assertEqual([e for e in _events(self.b.stream, "work.intake")
                          if e.payload.get("work_id") == wid], [])

    def _bind(self, name, gear=4):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        d, ap = make_chain(name)
        self.dec = AuditedGearDecider(ap)
        self.b.bind_audit(self.dec)
        _server_switch(d, ap, gear)
        return ap

    def _notes(self, wid):
        return [e for e in _events(self.b.stream, "work.recovery.skipped")
                if e.payload.get("work_id") == wid]

    def _fresh_b(self):
        return LocalBody(root=self.b.root, body_id="body-b", peers=list(self.b.peers))

    def _assert_item_unknown(self, p, wid):
        self.assertEqual(p["work_id"], wid)
        self.assertEqual(p["outcome"], "item_unknown")
        self.assertEqual(p["from_peer"], "body-a")
        self.assertEqual(p.get("offer_from_body"), "body-a")
        self.assertIs(p["result_is_authorization"], False)
        self.assertIs(p["recovered"], True)
        self.assertEqual(p["recovery"], "item_unknown")
        self.assertIs(p["item_content_known"], False)
        self.assertIs(p["completion_recorded"], False)
        self.assertIsNone(p["action"])  # content not guessed
        self.assertNotIn("authorized", p)
        self.assertNotIn("deny_reason", p)
        self.assertNotIn("server_gear_claim", p)
        self.assertIsNone(p.get("decision_event_id"))
        self.assertNotIn(p["outcome"], ("done", "denied", "unconfirmable"))


class NoAuditTests(ItemUnknownBase):
    def test_sender_named_gets_one_item_unknown_result_and_no_decision(self):
        self._orphan("g1")
        rb = self.b.tick()
        self.assertFalse(rb["fenced"])
        self.assertEqual(rb["recovery"]["status"], "recovered")
        self.assertEqual(rb["recovery"]["outcome"], "item_unknown")
        res = _results(self.b, "g1")
        self.assertEqual(len(res), 1)
        self._assert_item_unknown(res[0].payload, "g1")
        self.assertEqual(_auth(self.b), [])
        self.assertEqual(_events(self.b.stream, "work.done"), [])
        for _ in range(4):
            self.b.tick()
        b2 = self._fresh_b()
        for _ in range(3):
            b2.tick()
        self.assertEqual(len(_results(self.b, "g1")), 1)
        self.assertEqual(_auth(self.b), [])

    def test_sender_flows_back_and_sender_records_it_once(self):
        self._orphan("g2")
        offers_before = len(_events(self.a.stream, "work.offer"))
        self.b.tick()
        self.a.tick()
        seen = _seen(self.a, "g2")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].payload["outcome"], "item_unknown")
        self.assertIs(seen[0].payload["result_is_authorization"], False)
        self.assertTrue(seen[0].payload.get("recovered"))
        self.a.discard_peer_cursors()
        a2 = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))
        for _ in range(4):
            a2.tick()
            self.b.tick()
        self.assertEqual(len(_seen(self.a, "g2")), 1)
        self.assertEqual(len(_events(self.a.stream, "work.offer")), offers_before)
        self.assertEqual(len(_results(self.b, "g2")), 1)
        # the result authorizes nobody
        self.a.enqueue({"id": "a-local", "action": "shell"})
        self.assertEqual(self.a.loop.tick()["status"], "denied")

    def test_offer_from_body_only_is_enough_to_name_the_sender(self):
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "g3",
                                             "origin": "peer_work_intake",
                                             "offer_from_body": "body-a"})
        self.b.tick()
        res = _results(self.b, "g3")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["from_peer"], "body-a")
        self.a.tick()
        self.assertEqual([e.payload["outcome"] for e in _seen(self.a, "g3")], ["item_unknown"])

    def test_no_sender_is_skipped_and_noted_at_most_once(self):
        self._orphan("ghost", sender=False)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertEqual(rb["recovery"]["reason"], "item_unknown")
        self.assertEqual(_results(self.b), [])
        self.assertEqual(len(self._notes("ghost")), 1)
        self.assertIs(self._notes("ghost")[0].payload["result_is_authorization"], False)
        n = self.b.stream.count_events()
        for _ in range(4):
            self.b.tick()
        b2 = self._fresh_b()
        for _ in range(3):
            b2.tick()
        self.assertEqual(self.b.stream.count_events(), n)
        self.assertEqual(_auth(self.b), [])

    def test_sender_note_append_failure_is_retried_not_fenced(self):
        from prigogine.event_stream import EventStream
        self._orphan("ghost2", sender=False)
        real = EventStream.append

        def flaky(stream, kind, payload=None):
            if kind == "work.recovery.skipped":
                raise OSError("simulated")
            return real(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            rb = self.b.tick()
        self.assertFalse(rb["fenced"])
        self.assertEqual(self._notes("ghost2"), [])
        self.b.tick()
        self.assertEqual(len(self._notes("ghost2")), 1)

    def test_own_denial_on_record_reports_denied_not_item_unknown(self):
        self._orphan("d9")
        self.b.stream.append("auth.decision", {
            "body_id": "body-b", "action": "shell", "allowed": False,
            "reason": "unknown_or_missing_server_gear",
            "item": {"id": "d9", "work_id": "d9", "origin": "peer_work_intake"}})
        self.b.tick()
        res = _results(self.b, "d9")
        self.assertEqual(len(res), 1)
        p = res[0].payload
        self.assertEqual(p["outcome"], "denied")
        self.assertEqual(p["deny_reason"], "unknown_or_missing_server_gear")
        self.assertEqual(p["from_peer"], "body-a")
        self.assertEqual(p["recovery"], "result_only")
        self.assertIs(p["result_is_authorization"], False)
        self.assertEqual(len(_auth(self.b)), 1)
        self.a.tick()
        self.assertEqual([e.payload["outcome"] for e in _seen(self.a, "d9")], ["denied"])

    def test_own_denial_without_sender_still_skipped(self):
        self._orphan("d8", sender=False)
        self.b.stream.append("auth.decision", {
            "body_id": "body-b", "allowed": False, "reason": "x",
            "item": {"work_id": "d8"}})
        self.b.tick()
        self.assertEqual(_results(self.b), [])
        self.assertEqual(len(self._notes("d8")), 1)

    def test_unverifiable_work_done_without_audit_is_not_done(self):
        self._orphan("w9")
        self.b.stream.append("work.done", {"body_id": "body-b", "work_id": "w9",
                                           "audit_event_id": "fake"})
        self.b.tick()
        res = _results(self.b, "w9")
        self.assertEqual(len(res), 1)
        self._assert_item_unknown(res[0].payload, "w9")

    def test_result_append_failure_retried_next_tick_not_fenced(self):
        self._orphan("f9")
        with _fail_results(self.b, times=1):
            rb = self.b.tick()
        self.assertFalse(rb["fenced"])
        self.assertEqual(rb["recovery"]["status"], "result_failed")
        self.assertEqual(_results(self.b, "f9"), [])
        self.b.tick()
        self.assertEqual(len(_results(self.b, "f9")), 1)
        for _ in range(3):
            self.b.tick()
        self.assertEqual(len(_results(self.b, "f9")), 1)
        self.assertEqual(_auth(self.b), [])

    def test_rotation_still_reaches_other_orphans(self):
        self._orphan("ghost3", sender=False)  # stays an orphan forever
        self.a.offer_work("k7", action="shell")
        self.b.pull_peers()
        _pull_only(self.b)
        self._orphan("g7")
        for _ in range(4):
            self.b.tick()
        self.assertEqual(len(_results(self.b, "k7")), 1)
        self.assertEqual(_results(self.b, "k7")[0].payload["outcome"], "denied")
        self.assertEqual(len(_results(self.b, "g7")), 1)
        self.assertEqual(len(self._notes("ghost3")), 1)
        self.assertEqual(_results(self.b, "ghost3"), [])


class AuditedTests(ItemUnknownBase):
    def _fresh_bound_b(self):
        from audited_decision import AuditedGearDecider
        fresh = LocalBody(root=self.b.root, body_id="body-b", peers=list(self.b.peers))
        fresh.bind_audit(AuditedGearDecider(self.dec.appender))
        return fresh

    def test_audited_grant_and_completion_on_record_reports_done(self):
        ap = self._bind("s38_done", 4)
        self._orphan("a1")
        r = self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="a1")
        self.assertTrue(r.allowed)
        from audited_decision import record_followup, WORK_DONE_EVENT_TYPE, POLL_OK_EVENT_TYPE
        link = {"body_id": "body-b", "item_id": "a1", "auth_event_id": r.audit_event_id}
        w = record_followup(ap, WORK_DONE_EVENT_TYPE, link, body_id="body-b")
        self.assertTrue(w.recorded)
        self.assertTrue(record_followup(ap, POLL_OK_EVENT_TYPE, link, body_id="body-b").recorded)
        auth_n = _audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        res = _results(self.b, "a1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "done")
        self.assertEqual(res[0].payload["from_peer"], "body-a")
        self.assertIs(res[0].payload["result_is_authorization"], False)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_audited_grant_without_completion_reports_unrecorded(self):
        ap = self._bind("s38_unrec", 4)
        self._orphan("a2")
        r = self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="a2")
        self.assertTrue(r.allowed)
        self.b.tick()
        res = _results(self.b, "a2")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "unrecorded")
        self.assertIs(res[0].payload["completion_recorded"], False)
        self.assertEqual(_audit_count(ap, "WORK_DONE"), 0)

    def test_audited_denial_on_record_reports_denied(self):
        ap = self._bind("s38_deny", 2)
        self._orphan("a3")
        r = self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="a3")
        self.assertFalse(r.allowed)
        auth_n = _audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        res = _results(self.b, "a3")
        self.assertEqual([e.payload["outcome"] for e in res], ["denied"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_audited_never_decided_gets_item_unknown_not_redecided(self):
        ap = self._bind("s38_none", 4)
        self._orphan("a4")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        sig = _audit_signature(ap)
        self.b.tick()
        res = _results(self.b, "a4")
        self.assertEqual(len(res), 1)
        self._assert_item_unknown(res[0].payload, "a4")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_signature(ap), sig)
        for _ in range(3):
            self._fresh_bound_b().tick()
        self.assertEqual(len(_results(self.b, "a4")), 1)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_legacy_itemless_record_with_unknown_item_is_item_unknown(self):
        ap = self._bind("s38_legacy", 4)
        self._orphan("a5")
        legacy = self.dec.decide_from_chain(action="shell", body_id="body-b")
        self.assertTrue(legacy.audit_recorded)
        auth_n = _audit_count(ap, "AUTH_DECISION")
        sig = _audit_signature(ap)
        self.b.tick()
        res = _results(self.b, "a5")
        self.assertEqual(len(res), 1)
        self._assert_item_unknown(res[0].payload, "a5")
        self.assertEqual(res[0].payload["legacy_event_id"], legacy.audit_event_id)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_signature(ap), sig)

    def test_audit_lookup_failure_skips_and_retries_later(self):
        ap = self._bind("s38_io", 4)
        self._orphan("a6")
        with mock.patch("audited_decision.find_item_records", side_effect=OSError("io")):
            rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertEqual(_results(self.b, "a6"), [])
        self.b.tick()
        self.assertEqual(len(_results(self.b, "a6")), 1)

    def test_known_item_unconfirmable_keeps_its_own_name(self):
        # item content known (item copy present) + legacy record -> still "unconfirmable"
        self._bind("s38_known", 4)
        self.a.offer_work("a7", action="shell")
        self.b.pull_peers()
        _pull_only(self.b)
        self.dec.decide_from_chain(action="shell", body_id="body-b")
        self.b.tick()
        self.assertEqual([e.payload["outcome"] for e in _results(self.b, "a7")],
                         ["unconfirmable"])


if __name__ == "__main__":
    unittest.main()
