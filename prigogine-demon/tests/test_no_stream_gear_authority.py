"""Slice 25: no prototype event stream is an authority for the server gear.

Rule (same as slice 24 for local bodies, now for every BodyLoop):
- Any gear.set in a prototype event stream is a recorded claim, whatever "source" says.
- A BodyLoop without an audit cross-check (audit_decider=None) has server gear unknown
  and denies every authorization; the denial is appended to its own stream; the loop
  continues, not fenced.
- Upstream absence display without cross-check is unknown, not the default 1.
- With an audit_decider, slices 9-22 cross-check applies: chain-derived gear (only
  GEAR_SWITCH updates it) must equal top-level current_gear, no known prefix divergence.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.body_loop import BodyLoop, FileUpstream  # noqa: E402
from prigogine.derived_state import DerivedState  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import LocalColony  # noqa: E402
from test_incremental_append import make_chain, all_events  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
from streaming_chain import PREFIX_DIVERGENCE_SEEN_KEY  # noqa: E402


def _kinds(stream):
    return [e.kind for e, _, _ in stream.iter_events()]


def _events(stream, kind):
    return [e for e, _, _ in stream.iter_events() if e.kind == kind]


def _audit_decisions(d):
    return [e for e in all_events(d) if e.get("event_type") == "AUTH_DECISION"]


def _set_top_gear(d, g):
    p = d / "audit-segments" / "state.json"
    st = json.loads(p.read_text())
    st["current_gear"] = g
    p.write_text(json.dumps(st))


def _server_switch(d, a, g):
    a.append({"event_type": "GEAR_SWITCH", "new_gear": g, "actor": "server"},
             memory_gear_source="api")
    _set_top_gear(d, g)


class SingleLoopNoStreamGearAuthority(unittest.TestCase):
    """Slice-1 single loop: BodyLoop constructed directly, not a LocalBody."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stream = EventStream(self.root / "stream")
        self.state = DerivedState(self.root / "checkpoint.json")
        self.spool = self.root / "spool.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _loop(self, **kw) -> BodyLoop:
        return BodyLoop(self.stream, self.state, FileUpstream(self.spool), **kw)

    def _enqueue(self, item):
        with open(self.spool, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(item) + "\n")

    # 1 -----------------------------------------------------------------
    def test_single_loop_stream_gear_set_4_shell_denied(self):
        for src in ("api", "server", "self"):
            self.stream.append("gear.set", {"server_gear": 4, "source": src})
        self._enqueue({"id": "s1", "action": "shell", "claimed_gear": 4})
        r = self._loop().tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertEqual(r["server_gear_display"], "unknown")
        self.assertEqual(r["server_gear_origin"], "no_audit_cross_check")
        self.assertFalse(r["fenced"])
        kinds = _kinds(self.stream)
        self.assertNotIn("work.done", kinds)
        self.assertNotIn("poll.ok", kinds)
        # denial recorded in its own stream
        denials = _events(self.stream, "auth.decision")
        self.assertEqual(len(denials), 1)
        self.assertFalse(denials[0].payload["allowed"])
        self.assertEqual(denials[0].payload["server_gear_origin"], "no_audit_cross_check")
        # claims recorded, derived cache untouched
        self.assertEqual(self.state.state.gear_claim_count, 3)
        self.assertEqual(self.state.state.last_claimed_gear, 4)
        self.assertEqual(self.state.server_gear, 1)
        # loop continues after denial: next tick upstream absent, not fenced
        r2 = self._loop().tick()
        self.assertEqual(r2["status"], "continue")
        self.assertEqual(r2["reason"], "upstream_absent")
        self.assertFalse(r2["fenced"])

    # 2 -----------------------------------------------------------------
    def test_observe_without_cross_check_denied(self):
        self._enqueue({"id": "o1", "action": "observe"})  # min gear 1; default 1 must not allow
        r = self._loop().tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])
        self.assertNotIn("work.done", _kinds(self.stream))

    def test_upstream_absent_display_unknown_without_cross_check(self):
        self.stream.append("gear.set", {"server_gear": 4, "source": "api"})
        r = self._loop().tick()
        self.assertEqual(r["reason"], "upstream_absent")
        self.assertIsNone(r["server_gear"])
        self.assertEqual(r["server_gear_display"], "unknown")
        self.assertFalse(r["fenced"])

    def test_stale_checkpoint_server_gear_not_used(self):
        """An old checkpoint caching server_gear 4 (slice-1 era) is not an authority."""
        self.state.save()
        ck = json.loads((self.root / "checkpoint.json").read_text())
        ck["server_gear"] = 4
        ck["gear_source"] = "api"
        (self.root / "checkpoint.json").write_text(json.dumps(ck))
        self.state = DerivedState(self.root / "checkpoint.json")
        self.assertEqual(self.state.server_gear, 4)  # cache still holds it ...
        for action in ("shell", "observe"):
            self._enqueue({"id": action, "action": action})
            r = self._loop().tick()
            self.assertEqual(r["status"], "denied", action)  # ... but is not used
            self.assertIsNone(r["server_gear"])

    def test_local_body_flag_irrelevant(self):
        """local_body_stream=True/False: same outcome without cross-check."""
        for flag in (False, True):
            self.stream.append("gear.set", {"server_gear": 4, "source": "api"})
            self._enqueue({"id": f"f{flag}", "action": "shell"})
            r = self._loop(local_body_stream=flag).tick()
            self.assertEqual(r["status"], "denied")
            self.assertIsNone(r["server_gear"])

    # 3: with audit cross-check -----------------------------------------
    def _audited_loop(self, name):
        d, a = make_chain(name)
        return d, a, self._loop(audit_decider=AuditedGearDecider(a))

    def test_with_cross_check_sufficient_server_gear_allows(self):
        d, a, loop = self._audited_loop("s25_allow")
        self.stream.append("gear.set", {"server_gear": 1, "source": "self"})  # claim, ignored
        _server_switch(d, a, 4)
        self._enqueue({"id": "s2", "action": "shell"})
        r = loop.tick()
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["server_gear"], 4)
        self.assertTrue(r["audit_recorded"])
        det = _audit_decisions(d)[-1]["details"]
        self.assertTrue(det["server_gear_origin"].startswith("cross_checked:"))

    def test_with_cross_check_stream_gear_set_4_does_not_raise_server_gear(self):
        d, a, loop = self._audited_loop("s25_claim")
        _server_switch(d, a, 2)
        self.stream.append("gear.set", {"server_gear": 4, "source": "api"})
        self._enqueue({"id": "s3", "action": "shell"})
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "server_gear_below_required")
        self.assertEqual(r["server_gear"], 2)

    def test_with_cross_check_mismatch_unknown_denied(self):
        d, a, loop = self._audited_loop("s25_mismatch")
        _server_switch(d, a, 4)
        _set_top_gear(d, 2)
        self.stream.append("gear.set", {"server_gear": 4, "source": "api"})
        self._enqueue({"id": "s4", "action": "shell"})
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])

    def test_with_cross_check_known_divergence_unknown_denied(self):
        d, a, loop = self._audited_loop("s25_div")
        _server_switch(d, a, 4)
        ck = json.loads((d / "ck.json").read_text())
        ck[PREFIX_DIVERGENCE_SEEN_KEY] = True
        (d / "ck.json").write_text(json.dumps(ck))
        self._enqueue({"id": "s5", "action": "shell"})
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertIsNone(r["server_gear"])

    def test_with_cross_check_upstream_absent_displays_cross_checked_gear(self):
        d, a, loop = self._audited_loop("s25_absent")
        _server_switch(d, a, 2)
        r = loop.tick()
        self.assertEqual(r["reason"], "upstream_absent")
        self.assertEqual(r["server_gear"], 2)
        self.assertEqual(r["server_gear_display"], 2)


class LocalBodyUnchanged(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_body_own_gear_set_4_shell_denied(self):
        a = self.colony.body("body-a")
        a.set_own_gear(4, source="api")
        a.enqueue({"id": "l1", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertEqual(r["server_gear_display"], "unknown")
        self.assertFalse(r["fenced"])

    def test_local_body_bound_cross_check_still_allows(self):
        a = self.colony.body("body-a")
        d, ap = make_chain("s25_local_bound")
        a.bind_audit(AuditedGearDecider(ap))
        _server_switch(d, ap, 4)
        a.enqueue({"id": "l2", "action": "shell"})
        r = a.tick()
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["server_gear"], 4)


class DerivedStateClaimsAnySource(unittest.TestCase):
    def test_gear_set_any_source_and_flag_is_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stream = EventStream(root / "stream")
            for src in ("api", "server", None):
                payload = {"server_gear": 5}
                if src is not None:
                    payload["source"] = src
                stream.append("gear.set", payload)
            for flag in (False, True):
                st = DerivedState(root / f"ck-{flag}.json", stream_gear_is_claim=flag)
                st.catch_up(stream)
                self.assertEqual(st.server_gear, 1)
                self.assertEqual(st.state.gear_claim_count, 3)
                self.assertEqual(st.state.last_claimed_gear, 5)
                self.assertEqual(st.state.gear_source, "bootstrap")


if __name__ == "__main__":
    unittest.main(verbosity=2)
