"""Slice 39: the slice 36 legacy rule is narrowed by provable linkage only.

An item-less legacy audit record no longer blocks an orphan when other irreversible
records prove it belongs to a different work (own-stream work.done / peer work.result
naming an audit event and a work, or audit WORK_DONE / POLL_OK linked by auth_event_id
and carrying an item_id). A legacy record that linkage proves is the orphan's own is
reported with its real outcome. Anything without such proof, or with conflicting
attributions, still blocks (-> one "unconfirmable" result, never a second decision).
Results already written (e.g. an earlier "unconfirmable") are never rewritten.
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

from prigogine.local_bodies import LocalBody, LocalColony  # noqa: E402
from tests.test_pulled_gets_outcome import (  # noqa: E402
    _events, _results, _audit_count, _pull_only, _fail_results,
)
from tests.test_legacy_undecidable import _audit_events, _audit_signature  # noqa: E402


class LegacyRuleNarrowedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "colony"
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    # --- helpers ----------------------------------------------------------
    def _bind(self, name, gear=4, audit_results=False):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        self.chain_dir, ap = make_chain(name)
        self.ap = ap
        self.dec = AuditedGearDecider(ap)
        self.b.bind_audit(self.dec)
        self.b.loop.audit_results = audit_results
        _server_switch(self.chain_dir, ap, gear)
        return ap

    def _gear(self, gear):
        from tests.test_local_gear_not_authority import _server_switch
        _server_switch(self.chain_dir, self.ap, gear)

    def _legacy_decision(self, action="shell", body_id="body-b"):
        r = self.dec.decide_from_chain(action=action, body_id=body_id)
        assert r.audit_recorded
        return r.audit_event_id

    def _followup(self, et, auth_id, item_id, **extra):
        from audited_decision import record_followup
        auth = [e for e in _audit_events(self.ap, "AUTH_DECISION") if e["event_id"] == auth_id][0]
        d = {"body_id": "body-b", "action": "shell", "auth_event_id": auth_id,
             "auth_hash": auth["hash"], "item_id": item_id}
        d.update(extra)
        r = record_followup(self.ap, et, d, body_id="body-b")
        assert r.recorded
        return r.event_id

    def _pull(self, wid, action="shell"):
        self.a.offer_work(wid, action=action)
        self.b.pull_peers()
        return _pull_only(self.b)

    def _fresh_b(self):
        from audited_decision import AuditedGearDecider
        fresh = LocalBody(root=self.b.root, body_id="body-b", peers=list(self.b.peers))
        fresh.bind_audit(AuditedGearDecider(self.dec.appender))
        fresh.loop.audit_results = self.b.loop.audit_results
        return fresh

    def _outcomes(self, wid):
        return [e.payload["outcome"] for e in _results(self.b, wid)]

    # --- unrelated legacy records excluded by sound attribution ------------

    def test_legacy_grant_of_other_peer_work_via_own_work_done_is_excluded(self):
        ap = self._bind("s39_other_done")
        self._pull("g1")
        lid = self._legacy_decision()  # grant of some other work, written before item ids
        # that other work's completion, recorded in the own stream with the grant's id
        self.b.stream.append("work.done", {"body_id": "body-b", "action": "shell",
                                           "item_id": "other-7", "audit_event_id": lid})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)  # decided once
        self.assertEqual(len(_results(self.b, "g1")), 1)
        self.assertNotEqual(self._outcomes("g1"), ["unconfirmable"])
        for _ in range(3):
            self._fresh_b().tick()
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)
        self.assertEqual(len(_results(self.b, "g1")), 1)

    def test_legacy_local_grant_via_own_work_done_is_excluded(self):
        ap = self._bind("s39_local")
        self._pull("l1")
        lid = self._legacy_decision()  # a local upstream item's grant (pre slice 36)
        self.b.stream.append("work.done", {"body_id": "body-b", "action": "shell",
                                           "item_id": "local-42", "work_id": "local-42",
                                           "audit_event_id": lid})
        self.b.stream.append("poll.ok", {"body_id": "body-b"})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_legacy_grant_of_other_local_item_via_audit_work_done_item_id(self):
        ap = self._bind("s39_fu", audit_results=True)
        self._pull("f1")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "local-9")
        self._followup("POLL_OK", lid, "local-9")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_legacy_denial_of_other_peer_work_via_its_result_is_excluded(self):
        ap = self._bind("s39_deny", gear=2)
        self._pull("d1")
        lid = self._legacy_decision()  # denial of another peer work
        self.b.stream.append("work.result", {"work_id": "other-denied", "outcome": "denied",
                                             "from_peer": "body-a", "body_id": "body-b",
                                             "decision_event_id": lid,
                                             "result_is_authorization": False})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(self._outcomes("d1"), ["denied"])  # gear 2: real outcome is denial
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_legacy_grant_of_other_peer_work_via_result_naming_its_work_done(self):
        ap = self._bind("s39_res_wd", audit_results=True)
        self._pull("r1")
        lid = self._legacy_decision()
        wid_done = self._followup("WORK_DONE", lid, None)  # item-less follow-up
        self._followup("POLL_OK", lid, None)
        self.b.stream.append("work.result", {"work_id": "other-done", "outcome": "done",
                                             "from_peer": "body-a", "body_id": "body-b",
                                             "decision_event_id": wid_done,
                                             "result_is_authorization": False})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_itemless_legacy_work_done_linked_to_other_works_grant_is_excluded(self):
        ap = self._bind("s39_wd_link", audit_results=True)
        self._pull("k1")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, None)
        self.b.stream.append("work.done", {"body_id": "body-b", "item_id": "other-3",
                                           "audit_event_id": lid})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_real_other_peer_work_denied_before_item_ids_does_not_block(self):
        """End to end: another peer work really decided (denied) and resulted, as before
        slice 35 (decision without item_id); its result links the decision to it."""
        ap = self._bind("s39_e2e", gear=2)
        self._pull("z1")
        # emulate the pre-slice-35 code path for another peer item: decision without
        # item_id, then its work.result carrying the audit decision id.
        lid = self._legacy_decision()
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "z0",
                                             "origin": "peer_work_intake", "from_peer": "body-a"})
        self.b.stream.append("work.result", {"work_id": "z0", "outcome": "denied",
                                             "from_peer": "body-a", "body_id": "body-b",
                                             "decision_event_id": lid,
                                             "result_is_authorization": False})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["work_id"], "z1")
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    # --- legacy records that are this item's own: real outcome, no redecision ---

    def test_legacy_grant_proven_own_by_audit_work_done_reports_done(self):
        ap = self._bind("s39_own_done", audit_results=True)
        self._pull("o1")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "o1")
        self._followup("POLL_OK", lid, "o1")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        sig = _audit_signature(ap)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual(self._outcomes("o1"), ["done"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_audit_signature(ap), sig)

    def test_legacy_denial_cannot_be_proven_own_and_still_blocks(self):
        # a denial leaves no completion record naming the work, so an item-less denial
        # stays unattributable: still unconfirmable, never decided again.
        ap = self._bind("s39_own_deny", gear=2)
        self._pull("o2")
        self._legacy_decision()
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(self._outcomes("o2"), ["unconfirmable"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_legacy_grant_proven_own_without_completion_reports_unrecorded(self):
        ap = self._bind("s39_own_unrec", audit_results=True)
        self._pull("o3")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "o3")  # POLL_OK missing
        auth_n = _audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        self.assertEqual(self._outcomes("o3"), ["unrecorded"])
        self.assertIs(_results(self.b, "o3")[0].payload["completion_recorded"], False)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_item_unknown_orphan_legacy_proven_other_gets_item_unknown_not_decided(self):
        ap = self._bind("s39_iu")
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "u1",
                                             "origin": "peer_work_intake", "from_peer": "body-a"})
        lid = self._legacy_decision()
        self.b.stream.append("work.done", {"body_id": "body-b", "item_id": "other-1",
                                           "audit_event_id": lid})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        self.assertEqual(self._outcomes("u1"), ["item_unknown"])
        self.assertNotIn("legacy_event_id", _results(self.b, "u1")[0].payload)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    # --- ambiguous cases still block ----------------------------------------

    def test_genuine_legacy_decision_without_linkage_still_blocks(self):
        ap = self._bind("s39_genuine")
        self._pull("b1")
        lid = self._legacy_decision()
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(rb["recovery"]["legacy_event_id"], lid)
        self.assertEqual(self._outcomes("b1"), ["unconfirmable"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_link_naming_no_work_does_not_exclude(self):
        ap = self._bind("s39_noname", audit_results=True)
        self._pull("b2")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, None)  # local item without id: names nothing
        self.b.stream.append("work.done", {"body_id": "body-b", "audit_event_id": lid})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_conflicting_attributions_still_block(self):
        ap = self._bind("s39_conflict", audit_results=True)
        self._pull("c1")
        lid = self._legacy_decision()
        # an audit WORK_DONE says this grant completed c1 ...
        self._followup("WORK_DONE", lid, "c1")
        # ... while an own-stream work.done says it completed another work
        self.b.stream.append("work.done", {"body_id": "body-b", "item_id": "other-8",
                                           "audit_event_id": lid})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(self._outcomes("c1"), ["unconfirmable"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_followup_with_wrong_auth_hash_does_not_attribute(self):
        ap = self._bind("s39_hash", audit_results=True)
        self._pull("b7")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "other-8", auth_hash="00" * 32)
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_unconfirmable_or_item_unknown_result_is_not_a_link(self):
        ap = self._bind("s39_nolink")
        self._pull("b8")
        lid = self._legacy_decision()
        self.b.stream.append("work.result", {"work_id": "other-x", "outcome": "unconfirmable",
                                             "decision_event_id": lid, "recovered": True})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_one_unattributed_candidate_among_excluded_ones_still_blocks(self):
        ap = self._bind("s39_mixed")
        self._pull("b9")
        lid = self._legacy_decision()
        self.b.stream.append("work.done", {"body_id": "body-b", "item_id": "other-2",
                                           "audit_event_id": lid})
        lid2 = self._legacy_decision()  # unattributed
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(rb["recovery"]["legacy_event_id"], lid2)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    # --- append-only: earlier unconfirmable results stay ---------------------

    def test_existing_unconfirmable_result_is_not_revisited(self):
        ap = self._bind("s39_past")
        self._pull("p1")
        lid = self._legacy_decision()
        self.b.tick()
        self.assertEqual(self._outcomes("p1"), ["unconfirmable"])
        # later a link appears proving the legacy record was another work's
        self.b.stream.append("work.done", {"body_id": "body-b", "item_id": "other-4",
                                           "audit_event_id": lid})
        auth_n = _audit_count(ap, "AUTH_DECISION")
        for _ in range(3):
            self._fresh_b().tick()
        self.assertEqual(self._outcomes("p1"), ["unconfirmable"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)


if __name__ == "__main__":
    unittest.main()
