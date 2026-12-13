"""Slice 26: the body does not own the membrane that opens its own door.

1. AuditedGearDecider.decide(server_gear=...) records the caller value as a claim;
   authorization uses the same cross-check as decide_from_chain.
2. Audit-chain append has a writer role. A local body writes only through a body-role
   appender: result-class events (AUTH_DECISION, WORK_DONE, POLL_OK) only. GEAR_SWITCH
   and top-level current_gear are refused; the attempt is a claim in the body's own
   stream; the authoritative gear is unchanged; the loop continues; no fence.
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

from prigogine.local_bodies import LocalColony, AUDIT_AUTHORITY_CLAIM_KIND  # noqa: E402
from test_incremental_append import make_chain, all_events, chain_bytes, assert_prefix_preserved  # noqa: E402
from audited_decision import AuditedGearDecider, observe_cross_checked_gear  # noqa: E402
from incremental_append import IncrementalAppender, WriterRoleError  # noqa: E402
from side_current import SideCurrent  # noqa: E402


def _state(d):
    return json.loads((d / "audit-segments" / "state.json").read_text())


def _ck(d):
    return json.loads((d / "ck.json").read_text())


def _authority(d, a):
    """(checkpoint derived gear, top-level current_gear, cross-checked observed gear)."""
    g, _origin = observe_cross_checked_gear(a)
    return _ck(d).get("derived_gear"), _state(d).get("current_gear"), g


def _server(a):
    return IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="server")


def _last_auth(d):
    return [e for e in all_events(d) if e.get("event_type") == "AUTH_DECISION"][-1]


class CallerServerGearIsClaim(unittest.TestCase):
    def test_caller_4_chain_2_shell_denied(self):
        d, a = make_chain("s26_caller4")
        dec = AuditedGearDecider(a)
        r = dec.decide(server_gear=4, action="shell")
        self.assertFalse(r.allowed)
        self.assertEqual(r.server_gear, 2)
        self.assertEqual(r.reason, "server_gear_below_required")
        det = _last_auth(d)["details"]
        self.assertEqual(det["caller_server_gear_raw"], 4)
        self.assertTrue(det["caller_server_gear_is_claim"])
        self.assertEqual(det["server_gear"], 2)
        self.assertTrue(det["server_gear_origin"].startswith("cross_checked:"))

    def test_caller_4_matches_decide_from_chain(self):
        d1, a1 = make_chain("s26_same_a")
        d2, a2 = make_chain("s26_same_b")
        r1 = AuditedGearDecider(a1).decide(server_gear=4, action="shell")
        r2 = AuditedGearDecider(a2).decide_from_chain(action="shell")
        for k in ("allowed", "reason", "server_gear", "required_gear", "policy_allowed"):
            self.assertEqual(getattr(r1, k), getattr(r2, k), k)

    def test_caller_4_mismatch_unknown_denied(self):
        d, a = make_chain("s26_caller_mismatch")
        _server(a).append({"event_type": "GEAR_SWITCH", "new_gear": 4, "actor": "server"},
                          memory_gear_source="api")
        # top-level stays 2 -> mismatch -> unknown
        r = AuditedGearDecider(a).decide(server_gear=4, action="shell")
        self.assertFalse(r.allowed)
        self.assertIsNone(r.server_gear)
        self.assertEqual(r.reason, "unknown_or_missing_server_gear")

    def test_server_sets_4_then_caller_1_does_not_lower(self):
        d, a = make_chain("s26_caller_low")
        srv = _server(a)
        srv.append({"event_type": "GEAR_SWITCH", "new_gear": 4, "actor": "server"},
                   memory_gear_source="api")
        srv.set_top_level_current_gear(4)
        r = AuditedGearDecider(a).decide(server_gear=1, action="shell")
        self.assertTrue(r.allowed)
        self.assertEqual(r.server_gear, 4)
        det = _last_auth(d)["details"]
        self.assertEqual(det["caller_server_gear_raw"], 1)


class WriterRoleGate(unittest.TestCase):
    def test_body_role_appender_refuses_gear_switch_nothing_written(self):
        d, a = make_chain("s26_role_switch")
        body_app = IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="body")
        before = chain_bytes(d)
        ck_before = (d / "ck.json").read_bytes()
        auth_before = _authority(d, a)
        with self.assertRaises(WriterRoleError):
            body_app.append({"event_type": "GEAR_SWITCH", "new_gear": 4, "actor": "body"},
                            memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual((d / "ck.json").read_bytes(), ck_before)
        self.assertEqual(_authority(d, a), auth_before)

    def test_body_role_appender_refuses_other_non_result_events(self):
        d, a = make_chain("s26_role_other")
        body_app = IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="body")
        before = chain_bytes(d)
        for et in ("PREFIX_DIVERGENCE", "TOOL_CALL", "INTENT_BLOCK", None):
            with self.assertRaises(WriterRoleError, msg=et):
                body_app.append({"event_type": et}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)

    def test_body_role_appender_allows_result_events(self):
        d, a = make_chain("s26_role_result")
        body_app = IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="body")
        n0 = len(all_events(d))
        for et in ("AUTH_DECISION", "WORK_DONE", "POLL_OK"):
            body_app.append({"event_type": et, "actor": "body"}, memory_gear_source="api")
        self.assertEqual(len(all_events(d)), n0 + 3)

    def test_body_role_cannot_set_top_level_current_gear(self):
        d, a = make_chain("s26_role_top")
        body_app = IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="body")
        st_before = (d / "audit-segments" / "state.json").read_bytes()
        with self.assertRaises(WriterRoleError):
            body_app.set_top_level_current_gear(4)
        self.assertEqual((d / "audit-segments" / "state.json").read_bytes(), st_before)

    def test_server_role_appends_gear_switch_and_sets_top_level(self):
        d, a = make_chain("s26_role_server")
        srv = _server(a)
        srv.append({"event_type": "GEAR_SWITCH", "new_gear": 4, "actor": "server"},
                   memory_gear_source="api")
        srv.set_top_level_current_gear(4)
        self.assertEqual(_authority(d, a), (4, 4, 4))
        r = AuditedGearDecider(a).decide_from_chain(action="shell")
        self.assertTrue(r.allowed)

    def test_server_role_illegal_top_level_refused(self):
        d, a = make_chain("s26_role_server_bad")
        st_before = (d / "audit-segments" / "state.json").read_bytes()
        from incremental_append import AuditAppendError
        for bad in (None, True, 4.5, "LET_GO", 6, 0):
            with self.assertRaises(AuditAppendError, msg=bad):
                _server(a).set_top_level_current_gear(bad)
        self.assertEqual((d / "audit-segments" / "state.json").read_bytes(), st_before)

    def test_side_current_role_only_prefix_divergence(self):
        d, a = make_chain("s26_role_side")
        side_app = IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="side_current")
        before = chain_bytes(d)
        for ev in ({"event_type": "GEAR_SWITCH", "new_gear": 4}, {"event_type": "AUTH_DECISION"}):
            with self.assertRaises(WriterRoleError):
                side_app.append(ev, memory_gear_source="api")
        with self.assertRaises(WriterRoleError):
            side_app.set_top_level_current_gear(4)
        self.assertEqual(chain_bytes(d), before)
        side_app.append({"event_type": "PREFIX_DIVERGENCE", "actor": "side_current"},
                        memory_gear_source="api")
        self.assertEqual(all_events(d)[-1]["event_type"], "PREFIX_DIVERGENCE")

    def test_unknown_writer_role_rejected_at_construction(self):
        d, a = make_chain("s26_role_unknown")
        with self.assertRaises(ValueError):
            IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="admin")

    def test_append_has_no_per_call_role_argument(self):
        import inspect
        params = inspect.signature(IncrementalAppender.append).parameters
        self.assertNotIn("writer_role", params)


class LocalBodyCannotWriteAuthority(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root / "colony")

    def tearDown(self):
        self.tmp.cleanup()

    def _claims(self, body):
        return [e for e, _, _ in body.stream.iter_events()
                if e.kind == AUDIT_AUTHORITY_CLAIM_KIND]

    def test_bind_gives_body_role_appender(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_bind")
        a.bind_audit(AuditedGearDecider(ap))
        self.assertEqual(ap.writer_role, "server")
        self.assertEqual(a.audit_decider.appender.writer_role, "body")
        self.assertEqual(a.loop.audit_decider.appender.writer_role, "body")

    def test_body_gear_switch_refused_claim_recorded_authority_unchanged(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_switch")
        a.bind_audit(AuditedGearDecider(ap))
        before = chain_bytes(d)
        auth_before = _authority(d, a)
        out = a.append_audit_event({"event_type": "GEAR_SWITCH", "new_gear": 4, "actor": "body-a"})
        self.assertFalse(out["appended"])
        self.assertTrue(out["refused"])
        self.assertEqual(out["reason"], "writer_role_body_cannot_write_authority")
        self.assertFalse(out["fenced"])
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual(_authority(d, a), auth_before)
        claims = self._claims(a)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].payload["attempted_event_type"], "GEAR_SWITCH")
        self.assertEqual(claims[0].payload["attempted_new_gear"], 4)
        self.assertTrue(claims[0].payload["claim_only"])
        # shell still denied: cross-checked gear is 2
        a.enqueue({"id": "x", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["server_gear"], 2)
        self.assertFalse(r["fenced"])

    def test_body_top_level_change_refused_claim_recorded(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_top")
        a.bind_audit(AuditedGearDecider(ap))
        st_before = (d / "audit-segments" / "state.json").read_bytes()
        out = a.set_audit_top_level_gear(4)
        self.assertFalse(out["changed"])
        self.assertTrue(out["refused"])
        self.assertFalse(out["fenced"])
        self.assertEqual((d / "audit-segments" / "state.json").read_bytes(), st_before)
        claims = self._claims(a)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].payload["attempt"], "set_top_level_current_gear")
        self.assertEqual(claims[0].payload["attempted_current_gear"], 4)

    def test_body_still_writes_own_auth_decision_work_done_poll_ok(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_results")
        a.bind_audit(AuditedGearDecider(ap))
        srv = _server(ap)
        srv.append({"event_type": "GEAR_SWITCH", "new_gear": 4, "actor": "server"},
                   memory_gear_source="api")
        srv.set_top_level_current_gear(4)
        a.loop.audit_results = True
        a.enqueue({"id": "w", "action": "shell"})
        before = chain_bytes(d)
        r = a.tick()
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["server_gear"], 4)
        types = [e.get("event_type") for e in all_events(d)]
        self.assertEqual(types[-3:], ["AUTH_DECISION", "WORK_DONE", "POLL_OK"])
        assert_prefix_preserved(self, before, chain_bytes(d))
        # explicit body append of its own result event also works
        out = a.append_audit_event({"event_type": "POLL_OK", "actor": "body-a"})
        self.assertTrue(out["appended"])

    def test_body_denied_decision_is_still_audited(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_denied")
        a.bind_audit(AuditedGearDecider(ap))
        a.enqueue({"id": "s", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertTrue(r["audit_recorded"])
        self.assertEqual(_last_auth(d)["event_type"], "AUTH_DECISION")

    def test_body_cannot_use_its_side_current_appender_for_gear_switch(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_side_bypass")
        side = SideCurrent(d / "events.json", d / "audit-segments", d / "ck.json", appender=ap)
        a.bind_audit(AuditedGearDecider(ap), side_current=side)
        before = chain_bytes(d)
        auth_before = _authority(d, ap)
        with self.assertRaises(WriterRoleError):
            a.side_current.appender.append({"event_type": "GEAR_SWITCH", "new_gear": 4},
                                           memory_gear_source="api")
        with self.assertRaises(WriterRoleError):
            a.loop.side_current.appender.append({"event_type": "GEAR_SWITCH", "new_gear": 4},
                                                memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual(_authority(d, ap), auth_before)

    def test_peer_absent_after_refused_authority_attempt_not_fenced(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        d, ap = make_chain("s26_lb_peer")
        a.bind_audit(AuditedGearDecider(ap))
        out = a.append_audit_event({"event_type": "GEAR_SWITCH", "new_gear": 4})
        self.assertTrue(out["refused"])
        out2 = a.set_audit_top_level_gear(4)
        self.assertTrue(out2["refused"])
        shutil.rmtree(self.root / "colony" / "body-c" / "stream")
        for _ in range(3):
            ra, rb = a.tick(), b.tick()
            for r in (ra, rb):
                self.assertFalse(r["fenced"])
                pc = [p for p in r["peers"] if p["peer_id"] == "body-c"][0]
                self.assertEqual(pc["reason"], "peer_absent")
        self.assertEqual(_authority(d, ap)[2], 2)

    def test_side_current_divergence_still_recorded_when_body_bound(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s26_lb_side")
        side = SideCurrent(d / "events.json", d / "audit-segments", d / "ck.json", appender=ap)
        a.bind_audit(AuditedGearDecider(ap), side_current=side)
        # slice 26: the side-current the body can reach is restricted to PREFIX_DIVERGENCE
        self.assertEqual(side.appender.writer_role, "side_current")
        self.assertEqual(ap.writer_role, "server")  # the caller's own appender is untouched
        # rewrite a sealed middle block in the base
        base = d / "events.json"
        data = bytearray(base.read_bytes())
        idx = data.find(b'"actor": "runtime"')
        data[idx + 10] = ord("X")
        base.write_bytes(bytes(data))
        for _ in range(4):
            side.step()
        types = [e.get("event_type") for e in all_events(d)]
        self.assertIn("PREFIX_DIVERGENCE", types)
        a.enqueue({"id": "o", "action": "observe"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])

    def test_unbound_body_attempt_records_claim_no_fence(self):
        a = self.colony.body("body-a")
        out = a.append_audit_event({"event_type": "GEAR_SWITCH", "new_gear": 4})
        self.assertTrue(out["refused"])
        self.assertEqual(out["reason"], "no_audit_binding")
        self.assertFalse(out["fenced"])
        self.assertEqual(len(self._claims(a)), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
