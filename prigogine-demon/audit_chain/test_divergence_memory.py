"""Slice 22: divergence memory lives on the irreversible chain (sticky checkpoint flag).

The local side_current.json is a discardable scan cursor. Deleting it must not
restore authorization once the chain carries PREFIX_DIVERGENCE and the audit
checkpoint has recorded it.
"""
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
from test_incremental_append import make_chain, all_events  # noqa: E402
from test_side_current import rewrite_in_place  # noqa: E402
from audited_decision import AuditedGearDecider, observe_cross_checked_gear  # noqa: E402
from incremental_append import IncrementalAppender  # noqa: E402
from streaming_chain import ChainVerifier, PREFIX_DIVERGENCE_SEEN_KEY as KEY  # noqa: E402
from side_current import (  # noqa: E402
    SideCurrent, PREFIX_DIVERGENCE, _self_hash, _save_json_atomic,
)


def rewrite_middle(d: Path):
    seg = d / "audit-segments" / "segment-000001.jsonl"
    pos = seg.read_bytes().find(b'"actor": "runtime"', len(seg.read_bytes()) // 2)
    rewrite_in_place(seg, pos, b'"actor": "runtime"', b'"actor": "runtimX"')


def side_for(d, a):
    return SideCurrent(d / "events.json", d / "audit-segments", d / "ck.json",
                       d / "side_current.json", appender=a)


def force_local_divergence(d: Path):
    st = {"side_current_version": 1, "next_name": "base", "divergence_known": True,
          "divergence": {"reason": "simulated", "detected_at": 0, "append_error": "sim"},
          "steps_done": 0, "last_checked": None, "last_bytes_read": 0, "last_reason": "sim"}
    st["self_sha256"] = _self_hash(st)
    _save_json_atomic(d / "side_current.json", st)


def body(d, a, items=(), side=None):
    b = d / "body"
    b.mkdir(exist_ok=True)
    stream = EventStream(b / "stream")
    state = DerivedState(b / "checkpoint.json")
    spool = b / "spool.jsonl"
    spool.write_text("".join(json.dumps(i) + "\n" for i in items))
    return BodyLoop(stream, state, FileUpstream(spool), body_id="body-test",
                    audit_decider=AuditedGearDecider(a, side_path=d / "side_current.json"),
                    audit_results=True, side_current=side)


class DivergenceMemoryTests(unittest.TestCase):
    def _chain_with_divergence(self, name):
        d, a = make_chain(name)
        side = side_for(d, a)
        self.assertTrue(side.step().matched)  # base
        rewrite_middle(d)
        r = side.step()  # segment-000001 -> divergence, PREFIX_DIVERGENCE appended
        self.assertFalse(r.matched)
        self.assertTrue(r.divergence_event_appended)
        self.assertIn(PREFIX_DIVERGENCE, [e.get("event_type") for e in all_events(d)])
        ck = json.loads((d / "ck.json").read_text())
        self.assertIs(ck.get(KEY), True, "appending PREFIX_DIVERGENCE must set sticky flag")
        return d, a, side

    def test_delete_side_file_still_denies_when_chain_and_checkpoint_know(self):
        d, a, _ = self._chain_with_divergence("s22_del")
        (d / "side_current.json").unlink()
        self.assertFalse((d / "side_current.json").exists())

        dec = AuditedGearDecider(a, side_path=d / "side_current.json")
        r = dec.decide_from_chain(action="explore", claimed_gear=4, body_id="t")
        self.assertTrue(r.audit_recorded)
        self.assertFalse(r.allowed)
        self.assertIsNone(r.server_gear)
        self.assertEqual(r.reason, "unknown_or_missing_server_gear")
        g, origin = observe_cross_checked_gear(a)
        self.assertIsNone(g)
        self.assertEqual(origin, "prefix_divergence")
        # the decision's own AUTH_DECISION did not clear the sticky flag
        ck = json.loads((d / "ck.json").read_text())
        self.assertIs(ck.get(KEY), True)
        # later events (incl. a GEAR_SWITCH-free AUTH_DECISION) keep it
        a.append({"event_type": "TOOL_CALL", "actor": "t"}, memory_gear_source="api")
        self.assertIs(json.loads((d / "ck.json").read_text()).get(KEY), True)

    def test_sticky_flag_survives_streaming_verify_from_checkpoint_and_reset(self):
        d, a, _ = self._chain_with_divergence("s22_verify")
        # here the rewritten middle makes streaming verify fail (prefix_changed ->
        # reset -> self_hash_mismatch). The sticky flag from the old checkpoint is kept.
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertFalse(v.ok)
        self.assertIs(json.loads((d / "ck.json").read_text()).get(KEY), True)

        # clean chain: PREFIX_DIVERGENCE appended by the appender, no rewrite
        d2, a2 = make_chain("s22_verify_clean")
        a2.append({"event_type": PREFIX_DIVERGENCE, "actor": "side_current"}, memory_gear_source="api")
        v = ChainVerifier(d2 / "events.json", d2 / "audit-segments", d2 / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint)
        self.assertIs(json.loads((d2 / "ck.json").read_text()).get(KEY), True)
        # checkpoint discarded -> full rescan from genesis re-reads the event
        (d2 / "ck.json").unlink()
        v = ChainVerifier(d2 / "events.json", d2 / "audit-segments", d2 / "ck.json").verify()
        self.assertTrue(v.ok)
        self.assertFalse(v.started_from_checkpoint)
        self.assertIs(json.loads((d2 / "ck.json").read_text()).get(KEY), True)

    def test_prefix_divergence_does_not_change_derived_gear(self):
        d, a = make_chain("s22_gear")
        before = json.loads((d / "ck.json").read_text())
        a.append({"event_type": PREFIX_DIVERGENCE, "actor": "side_current"}, memory_gear_source="api")
        after = json.loads((d / "ck.json").read_text())
        self.assertEqual(after["derived_gear"], before["derived_gear"])
        self.assertEqual(after["gear_status"], before["gear_status"])
        self.assertIs(after.get(KEY), True)

    def test_append_failure_local_only_then_both_deleted_is_accepted_window(self):
        d, a = make_chain("s22_local")

        class Boom:
            def append(self, *a, **k):
                raise OSError("sim-append-fail")

        side = SideCurrent(d / "events.json", d / "audit-segments", d / "ck.json",
                           d / "side_current.json", appender=Boom())
        self.assertTrue(side.step().matched)
        rewrite_middle(d)
        r = side.step()
        self.assertFalse(r.matched)
        self.assertFalse(r.divergence_event_appended)
        self.assertNotIn(PREFIX_DIVERGENCE, [e.get("event_type") for e in all_events(d)])
        ck = json.loads((d / "ck.json").read_text())
        self.assertFalse(ck.get(KEY, False))

        dec = AuditedGearDecider(a, side_path=d / "side_current.json")
        r1 = dec.decide_from_chain(action="explore", body_id="t")
        self.assertFalse(r1.allowed, "local side state alone must deny")
        self.assertIsNone(r1.server_gear)

        # accepted window: local cursor deleted AND chain never got the event
        (d / "side_current.json").unlink()
        g, origin = observe_cross_checked_gear(a)
        self.assertIsNotNone(g)
        self.assertNotEqual(origin, "prefix_divergence")

    def test_live_decision_does_not_read_prefix_for_divergence_memory(self):
        d, a, _ = self._chain_with_divergence("s22_live")
        (d / "side_current.json").unlink()
        ck = json.loads((d / "ck.json").read_text())
        sealed_total = sum(int(m["offset"]) for m in ck["files"].values())
        self.assertEqual(a.prefix_check, "none")
        dec = AuditedGearDecider(a, side_path=d / "side_current.json")

        import streaming_chain
        calls = {"verify": 0}
        orig = streaming_chain.ChainVerifier.verify

        def counted(self, *x, **k):
            calls["verify"] += 1
            return orig(self, *x, **k)

        streaming_chain.ChainVerifier.verify = counted
        import incremental_append
        incremental_append.ChainVerifier.verify = counted
        a.prefix_bytes_read = 0
        try:
            r = dec.decide_from_chain(action="explore", body_id="t")
        finally:
            streaming_chain.ChainVerifier.verify = orig
            incremental_append.ChainVerifier.verify = orig
        self.assertFalse(r.allowed)
        self.assertEqual(a.prefix_bytes_read, 0)
        self.assertEqual(calls["verify"], 0, "live decision must not run a streaming verify")
        self.assertGreater(sealed_total, 0)

    def test_body_tick_advances_side_one_step_after_decision_without_fence(self):
        d, a = make_chain("s22_body")
        side = side_for(d, a)
        loop = body(d, a, [{"id": "x", "action": "explore"}, {"id": "y", "action": "explore"}], side=side)
        o1 = loop.tick()
        self.assertEqual(o1["status"], "ok")
        self.assertTrue(o1["side_current"]["stepped"])
        self.assertEqual(o1["side_current"]["file_checked"], "base")
        o2 = loop.tick()
        self.assertEqual(o2["side_current"]["file_checked"], "segment-000001.jsonl")
        o3 = loop.tick()  # upstream absent
        self.assertEqual(o3["status"], "continue")
        self.assertEqual(o3["side_current"]["file_checked"], "segment-000002.jsonl")
        for o in (o1, o2, o3):
            self.assertFalse(o["fenced"])
        self.assertFalse(loop.fenced)
        st = json.loads((d / "side_current.json").read_text())
        self.assertEqual(st["steps_done"], 3)

    def test_tick_uses_divergence_known_before_it_next_tick_sees_new_one(self):
        d, a = make_chain("s22_order")
        side = side_for(d, a)
        self.assertTrue(side.step().matched)  # base ok
        rewrite_middle(d)  # segment-000001 now divergent; not yet scanned by side
        loop = body(d, a, [{"id": "x", "action": "explore"}, {"id": "y", "action": "explore"}], side=side)
        o1 = loop.tick()
        # decision of this tick happened before the side step; divergence was not known yet
        self.assertEqual(o1["status"], "ok")
        self.assertEqual(o1["side_current"]["file_checked"], "segment-000001.jsonl")
        self.assertFalse(o1["side_current"]["matched"])
        self.assertFalse(o1["fenced"])
        o2 = loop.tick()
        self.assertEqual(o2["status"], "denied")
        self.assertIsNone(o2["server_gear"])
        self.assertFalse(o2["fenced"])
        # memory now on the chain + checkpoint: deleting the local cursor changes nothing
        (d / "side_current.json").unlink()
        o3 = loop.tick()
        self.assertEqual(o3["status"], "continue")
        self.assertEqual(o3["server_gear_display"], "unknown")
        self.assertEqual(o3["server_gear_origin"], "prefix_divergence")
        self.assertFalse(o3["fenced"])

    def test_side_step_exception_does_not_break_tick(self):
        d, a = make_chain("s22_boom")

        class BadSide:
            def step(self):
                raise RuntimeError("side broke")

        loop = body(d, a, [{"id": "x", "action": "explore"}], side=BadSide())
        o = loop.tick()
        self.assertEqual(o["status"], "ok")
        self.assertFalse(o["side_current"]["stepped"])
        self.assertIn("side broke", o["side_current"]["error"])
        self.assertFalse(o["fenced"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
