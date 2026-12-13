"""Slice 9 tests: body loop auth decisions -> AuditedGearDecider -> segmented audit chain."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (str(HERE), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.body_loop import BodyLoop, FileUpstream  # noqa: E402
from prigogine.derived_state import DerivedState  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from test_incremental_append import make_chain, all_events, chain_bytes, assert_prefix_preserved  # noqa: E402
from audited_decision import AuditedGearDecider, chain_server_gear  # noqa: E402
from streaming_chain import ChainVerifier  # noqa: E402


def stream_kinds(stream):
    return [e.kind for e, _, _ in stream.iter_events()]


def audit_decisions(d):
    return [e for e in all_events(d) if e.get("event_type") == "AUTH_DECISION"]


class BodyLoopAuditedTests(unittest.TestCase):
    def _setup(self, name, items):
        d, a = make_chain(name)
        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text("".join(json.dumps(i) + "\n" for i in items))
        loop = BodyLoop(stream, state, FileUpstream(spool), body_id="body-test",
                        audit_decider=AuditedGearDecider(a))
        return d, a, stream, loop

    def test_allow_written_to_audit_chain_not_slice1_stream(self):
        d, a, stream, loop = self._setup("s9_allow", [{"id": "t1", "action": "explore", "claimed_gear": 4}])
        before = chain_bytes(d)
        r = loop.tick()
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["server_gear"], 2)  # chain derived (gen: GEAR_SWITCH -> 2/3)
        self.assertTrue(r["audit_recorded"])
        self.assertNotIn("auth.decision", stream_kinds(stream))
        dec = audit_decisions(d)
        self.assertEqual(len(dec), 1)
        self.assertEqual(dec[0]["details"]["server_gear_origin"], "cross_checked:segment_state")  # slice 11
        self.assertEqual(dec[0]["event_id"], r["audit_event_id"])
        assert_prefix_preserved(self, before, chain_bytes(d))
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint and v.events_verified_this_run == 0)

    def test_deny_and_claimed_gear_ignored(self):
        d, a, stream, loop = self._setup("s9_deny", [{"id": "t2", "action": "shell", "claimed_gear": 4}])
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "server_gear_below_required")
        self.assertFalse(r["fenced"])
        det = audit_decisions(d)[-1]["details"]
        self.assertEqual(det["claimed_gear"], 4)
        self.assertEqual(det["server_gear"], 2)
        self.assertNotIn("work.done", stream_kinds(stream))

    def test_unknown_derived_gear_denies(self):
        d, a, stream, loop = self._setup("s9_unknown", [{"id": "t3", "action": "observe", "claimed_gear": 4}])
        c = json.loads((d / "ck.json").read_text())
        c["gear_status"] = "unknown_gear_in_chain"
        c["derived_gear"] = None
        (d / "ck.json").write_text(json.dumps(c))
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertTrue(r["audit_recorded"])
        det = audit_decisions(d)[-1]["details"]
        self.assertTrue(det["server_gear_origin"].startswith("chain_gear_status:"))

    def test_chain_server_gear_rejects_bad_values(self):
        for ck in ({}, {"gear_status": "unknown"}, {"gear_status": "from_chain", "derived_gear": 4.5},
                   {"gear_status": "from_chain", "derived_gear": True},
                   {"gear_status": "from_chain", "derived_gear": "LET_GO"},
                   {"gear_status": "from_chain", "derived_gear": 6}):
            gear, origin = chain_server_gear(ck)
            self.assertIsNone(gear, ck)

    def test_audit_failure_denies_and_loop_continues(self):
        d, a, stream, loop = self._setup("s9_fail", [{"id": "t4", "action": "observe"}])
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        data = last.read_bytes()
        pos = data.rfind(b'"actor": "runtime"')
        with open(last, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "runtimX"')
        before = chain_bytes(d)
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertTrue(r["reason"].startswith("audit_append_failed:"))
        self.assertFalse(r["audit_recorded"])
        self.assertFalse(r["fenced"])
        self.assertEqual(chain_bytes(d), before)
        self.assertNotIn("work.done", stream_kinds(stream))
        # loop continues: next tick with empty spool -> upstream absent, not fenced
        r2 = loop.tick()
        self.assertEqual(r2["status"], "continue")
        self.assertEqual(r2["reason"], "upstream_absent")
        self.assertFalse(r2["fenced"])

    def test_without_decider_unknown_gear_denies_even_observe(self):
        # slice 25: without an audit cross-check the server gear is unknown, so even
        # observe (min gear 1) is denied. The denial is recorded in the prototype
        # stream, nothing is written to the audit chain, and the loop is not fenced.
        d, a = make_chain("s9_legacy")
        body = d / "body"
        body.mkdir()
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text(json.dumps({"id": "x", "action": "observe"}) + "\n")
        r = BodyLoop(stream, state, FileUpstream(spool)).tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertFalse(r["fenced"])
        self.assertIn("auth.decision", stream_kinds(stream))
        self.assertNotIn("work.done", stream_kinds(stream))
        self.assertEqual(audit_decisions(d), [])

    def test_chain_gear_change_in_suffix_is_seen(self):
        # another writer appends a GEAR_SWITCH after the checkpoint; the decision must
        # use the gear from the verified suffix, read under the append lock.
        d, a = make_chain("s9_suffixgear")
        dec = AuditedGearDecider(a)
        old_ck = (d / "ck.json").read_bytes()
        a.append({"event_type": "GEAR_SWITCH", "new_gear": 1, "actor": "other"},
                 memory_gear_source="api")
        (d / "ck.json").write_bytes(old_ck)  # checkpoint lags behind disk
        # slice 11: top-level state.json still says 2 -> cross-check mismatch -> unknown
        r0 = dec.decide_from_chain(action="explore")
        self.assertIsNone(r0.server_gear)
        self.assertIn("gear_mismatch", r0_origin(d))
        set_state_gear(d, 1)  # A updates state.json together with the switch
        r = dec.decide_from_chain(action="explore")
        self.assertEqual(r.server_gear, 1)
        self.assertFalse(r.allowed)
        self.assertTrue(r.audit_recorded)

def set_state_gear(d, g):
    p = d / "audit-segments" / "state.json"
    st = json.loads(p.read_text())
    st["current_gear"] = g
    p.write_text(json.dumps(st))


def r0_origin(d):
    return audit_decisions(d)[-1]["details"]["server_gear_origin"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
