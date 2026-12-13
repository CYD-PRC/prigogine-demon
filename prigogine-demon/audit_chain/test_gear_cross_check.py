"""Slice 11: cross-check chain-derived gear vs A's top-level current_gear."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_incremental_append import make_chain, all_events, chain_bytes  # noqa: E402
from audited_decision import AuditedGearDecider, read_top_level_current_gear  # noqa: E402


def set_state(d, **kv):
    p = d / "audit-segments" / "state.json"
    st = json.loads(p.read_text())
    for k, v in kv.items():
        if v is ...:
            st.pop(k, None)
        else:
            st[k] = v
    p.write_text(json.dumps(st))


def set_base_top(d, **kv):
    p = d / "events.json"
    raw = p.read_bytes()
    close = raw.rfind(b"]")
    meta = json.loads(b"{" + raw[close + 1:].strip()[1:])
    for k, v in kv.items():
        if v is ...:
            meta.pop(k, None)
        else:
            meta[k] = v
    tail = json.dumps(meta)[1:-1]
    p.write_bytes(raw[:close + 1] + ((b", " + tail.encode()) if tail.strip() else b"") + b"}")


def origin(d):
    evs = [e for e in all_events(d) if e.get("event_type") == "AUTH_DECISION"]
    return evs[-1]["details"]["server_gear_origin"]


class CrossCheckTests(unittest.TestCase):
    def fresh(self, name):
        d, a = make_chain(name)
        return d, a, AuditedGearDecider(a)

    def test_agree_uses_gear(self):
        d, a, dec = self.fresh("s11_agree")  # chain 2, state.json 2
        r = dec.decide_from_chain(action="explore")
        self.assertTrue(r.allowed)
        self.assertEqual(r.server_gear, 2)
        self.assertEqual(origin(d), "cross_checked:segment_state")

    def test_disagree_denies(self):
        d, a, dec = self.fresh("s11_disagree")
        set_state(d, current_gear=3)
        r = dec.decide_from_chain(action="observe", claimed_gear=4)
        self.assertFalse(r.allowed)
        self.assertIsNone(r.server_gear)
        self.assertEqual(r.reason, "unknown_or_missing_server_gear")
        self.assertTrue(r.audit_recorded)
        self.assertTrue(origin(d).startswith("gear_mismatch:chain=2,top=3"))

    def test_top_level_missing_denies(self):
        d, a, dec = self.fresh("s11_missing")
        set_state(d, current_gear=...)
        set_base_top(d, current_gear=...)
        top = read_top_level_current_gear(a)
        self.assertEqual(top.status, "missing")
        r = dec.decide_from_chain(action="observe")
        self.assertFalse(r.allowed)
        self.assertIsNone(r.server_gear)

    def test_top_level_illegal_denies(self):
        for bad in (4.5, True, "LET_GO", 6, 0, None):
            d, a, dec = self.fresh(f"s11_illegal_{str(bad).replace('.', '_')}")
            set_state(d, current_gear=bad)
            top = read_top_level_current_gear(a)
            self.assertEqual(top.status, "illegal", bad)
            r = dec.decide_from_chain(action="observe", claimed_gear=4)
            self.assertFalse(r.allowed, bad)
            self.assertIsNone(r.server_gear)

    def test_state_unreadable_denies(self):
        d, a, dec = self.fresh("s11_unreadable")
        (d / "audit-segments" / "state.json").write_text("{broken")
        self.assertEqual(read_top_level_current_gear(a).status, "unreadable")
        before = chain_bytes(d)
        r = dec.decide_from_chain(action="observe")
        self.assertFalse(r.allowed)
        self.assertIsNone(r.server_gear)
        # A's TOP-KEY/gear_source gate also refuses to write when state.json is unreadable
        self.assertFalse(r.audit_recorded)
        self.assertEqual(chain_bytes(d), before)

    def test_reset_to_1_case(self):
        # A reset path (routes/runtime_api.py:613-618): current_gear=1 and event_log cleared.
        # Model: chain still carries GEAR_SWITCH->3 history? Use chain-derived 2 vs top 1.
        d, a, dec = self.fresh("s11_reset")
        set_state(d, current_gear=1)
        set_base_top(d, current_gear=1)
        r = dec.decide_from_chain(action="observe")
        self.assertFalse(r.allowed)  # chain 2 vs top 1 -> mismatch -> deny
        self.assertIsNone(r.server_gear)
        self.assertIn("gear_mismatch", origin(d))

    def test_reset_cleared_chain_denies(self):
        # chain has no GEAR_SWITCH -> chain-derived gear unknown, even if top-level is 1
        d, a, dec = self.fresh("s11_reset_empty")
        c = json.loads((d / "ck.json").read_text())
        c["gear_status"] = "unknown"
        c["derived_gear"] = None
        (d / "ck.json").write_text(json.dumps(c))
        set_state(d, current_gear=1)
        r = dec.decide_from_chain(action="observe")
        self.assertFalse(r.allowed)
        self.assertIsNone(r.server_gear)
        self.assertEqual(origin(d), "chain_gear_status:unknown")

    def test_segment_state_overrides_base_like_A(self):
        d, a, dec = self.fresh("s11_overlay")
        set_base_top(d, current_gear=4)   # stale base top-level
        set_state(d, current_gear=2)      # segment state is what A restores
        top = read_top_level_current_gear(a)
        self.assertEqual((top.gear, top.source), (2, "segment_state"))
        r = dec.decide_from_chain(action="explore")
        self.assertTrue(r.allowed)

    def test_base_tail_used_when_no_segment_state(self):
        d, a, dec = self.fresh("s11_basetail")
        (d / "audit-segments" / "state.json").unlink()
        set_base_top(d, current_gear=2)
        top = read_top_level_current_gear(a)
        self.assertEqual((top.gear, top.source), (2, "base_tail"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
