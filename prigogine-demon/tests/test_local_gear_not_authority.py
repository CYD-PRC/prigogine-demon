"""Slice 24: a local body's own stream is not an authority for the server gear.

Authorization of a local body uses only the audit-chain cross-checked server gear
(chain-derived gear == top-level current_gear, no known prefix divergence).
Without that cross-check the gear is unknown and authorization denies.
Denial is not a fence; peer / upstream absence is a fluctuation.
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

from prigogine.derived_state import DerivedState  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import LocalColony, PEER_OBSERVED_KIND  # noqa: E402
from test_incremental_append import make_chain, all_events, chain_bytes, assert_prefix_preserved  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
from side_current import SideCurrent  # noqa: E402
from streaming_chain import PREFIX_DIVERGENCE_SEEN_KEY  # noqa: E402


def _kinds(stream):
    return [e.kind for e, _, _ in stream.iter_events()]


def _audit_decisions(d):
    return [e for e in all_events(d) if e.get("event_type") == "AUTH_DECISION"]


def _set_top_gear(d, g):
    p = d / "audit-segments" / "state.json"
    st = json.loads(p.read_text())
    st["current_gear"] = g
    p.write_text(json.dumps(st))


def _server_switch(d, a, g):
    """Server-side gear switch in the audit chain + A-style top-level state.json."""
    a.append({"event_type": "GEAR_SWITCH", "new_gear": g, "actor": "server"},
             memory_gear_source="api")
    _set_top_gear(d, g)


class LocalGearNotAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root / "colony")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, body, name):
        d, a = make_chain(name)
        body.bind_audit(AuditedGearDecider(a))
        return d, a

    # 1 -----------------------------------------------------------------
    def test_own_set_gear_4_then_shell_denied(self):
        a = self.colony.body("body-a")
        a.set_own_gear(4, source="self")
        a.enqueue({"id": "s1", "action": "shell", "claimed_gear": 4})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertEqual(r["server_gear_display"], "unknown")
        self.assertFalse(r["fenced"])
        self.assertNotIn("work.done", _kinds(a.stream))
        # recorded as a claim only
        claims = [e for e, _, _ in a.stream.iter_events() if e.kind == "gear.set"]
        self.assertEqual(len(claims), 1)
        self.assertTrue(claims[0].payload.get("claim_only"))
        self.assertEqual(a.state.state.last_claimed_gear, 4)
        self.assertEqual(a.state.server_gear, 1)  # unchanged bootstrap cache, unused for auth

    def test_own_claim_self_authorize_denied(self):
        a = self.colony.body("body-a")
        a.set_own_gear(5)
        a.enqueue({"id": "s2", "action": "self_authorize"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["fenced"])

    # 2 -----------------------------------------------------------------
    def test_peer_claims_4_cannot_let_this_body_pass(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        c = self.colony.body("body-c")
        for peer in (b, c):
            peer.set_own_gear(4, source="peer_claim")
            peer.stream.append("auth.decision", {"body_id": peer.body_id, "allowed": True,
                                                 "server_gear": 4, "action": "shell"})
        a.enqueue({"id": "s3", "action": "shell", "claimed_gear": 4})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["fenced"])
        observed = [e for e, _, _ in a.stream.iter_events() if e.kind == PEER_OBSERVED_KIND]
        self.assertTrue(any(o.payload.get("peer_claimed_server_gear") == 4 for o in observed))
        self.assertNotIn("work.done", _kinds(a.stream))

    # 3 -----------------------------------------------------------------
    def test_no_audit_cross_check_unknown_denies_even_observe(self):
        a = self.colony.body("body-a")
        a.enqueue({"id": "o1", "action": "observe"})  # needs gear 1; default 1 must not allow
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])
        # upstream absent display: unknown, not the DerivedState default 1
        r2 = a.tick()
        self.assertEqual(r2["reason"], "upstream_absent")
        self.assertIsNone(r2["server_gear"])
        self.assertEqual(r2["server_gear_display"], "unknown")
        self.assertFalse(r2["fenced"])

    def test_stale_checkpoint_server_gear_not_used(self):
        """A slice-23 checkpoint that cached server_gear 4 is not an authority."""
        a = self.colony.body("body-a")
        ck = json.loads((a.root / "checkpoint.json").read_text()) if (a.root / "checkpoint.json").exists() else {}
        ck["server_gear"] = 4
        (a.root / "checkpoint.json").write_text(json.dumps(ck))
        a.state = DerivedState(a.root / "checkpoint.json", stream_gear_is_claim=True)
        a.loop.state = a.state
        a.enqueue({"id": "s4", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertIsNone(r["server_gear"])

    # 4 -----------------------------------------------------------------
    def test_multiple_bodies_peer_absent_continue_not_fenced(self):
        shutil.rmtree(self.root / "colony" / "body-c" / "stream")
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.set_own_gear(4)
        a.enqueue({"id": "s5", "action": "shell"})
        statuses = []
        for _ in range(3):
            ra, rb = a.tick(), b.tick()
            for r in (ra, rb):
                self.assertFalse(r["fenced"])
                pc = [p for p in r["peers"] if p["peer_id"] == "body-c"][0]
                self.assertEqual(pc["reason"], "peer_absent")
            statuses.append(ra["status"])
        # shell denied (own claim 4 is not authority), then upstream absent: both continue
        self.assertEqual(statuses, ["denied", "continue", "continue"])
        self.assertEqual(rb["reason"], "upstream_absent")

    # 5: bound audit cross-check -----------------------------------------
    def test_bound_cross_check_uses_server_gear_not_own_claim(self):
        a = self.colony.body("body-a")
        d, ap = self._bind(a, "s24_bound")
        _server_switch(d, ap, 2)
        a.set_own_gear(4, source="self")
        a.enqueue({"id": "s6", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "server_gear_below_required")
        self.assertEqual(r["server_gear"], 2)
        det = _audit_decisions(d)[-1]["details"]
        self.assertTrue(det["server_gear_origin"].startswith("cross_checked:"))

        # server raises to 4 (chain + top-level) -> shell allowed
        _server_switch(d, ap, 4)
        a.enqueue({"id": "s7", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["server_gear"], 4)
        self.assertTrue(r["audit_recorded"])

    def test_bound_cross_check_mismatch_unknown_denied_despite_own_claim(self):
        a = self.colony.body("body-a")
        d, ap = self._bind(a, "s24_mismatch")
        _server_switch(d, ap, 4)
        _set_top_gear(d, 2)  # top-level disagrees with chain-derived gear
        a.set_own_gear(4)
        a.enqueue({"id": "s8", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])

    def test_known_prefix_divergence_unknown_denied(self):
        a = self.colony.body("body-a")
        d, ap = self._bind(a, "s24_div")
        _server_switch(d, ap, 4)
        ck = json.loads((d / "ck.json").read_text())
        ck[PREFIX_DIVERGENCE_SEEN_KEY] = True
        (d / "ck.json").write_text(json.dumps(ck))
        a.set_own_gear(4)
        a.enqueue({"id": "s9", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])

    def test_local_body_tick_steps_side_current_after_decision(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s24_side")
        side = SideCurrent(d / "events.json", d / "audit-segments", d / "ck.json", appender=ap)
        a.bind_audit(AuditedGearDecider(ap), side_current=side)
        _server_switch(d, ap, 4)
        a.set_own_gear(1)
        a.enqueue({"id": "s10", "action": "shell"})
        before = chain_bytes(d)
        r = a.tick()
        self.assertEqual(r["status"], "ok")
        self.assertIn("side_current", r)
        self.assertTrue(r["side_current"].get("stepped"))
        self.assertFalse(r["fenced"])
        assert_prefix_preserved(self, before, chain_bytes(d))


if __name__ == "__main__":
    unittest.main(verbosity=2)
