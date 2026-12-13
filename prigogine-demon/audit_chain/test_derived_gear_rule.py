"""Slice 10: derived_gear only from A-style GEAR_SWITCH events (source-code comparison)."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_incremental_append import make_chain  # noqa: E402
from streaming_chain import ChainVerifier  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402


def ck(d):
    return json.loads((d / "ck.json").read_text())


class DerivedGearRuleTests(unittest.TestCase):
    def _fresh(self, name):
        d, a = make_chain(name)
        return d, a, AuditedGearDecider(a)

    def test_non_switch_events_with_new_gear_do_not_change_gear(self):
        d, a, dec = self._fresh("s10_nonswitch")
        a.append({"event_type": "GEAR_SWITCH", "old_gear": 2, "new_gear": 2}, memory_gear_source="api")
        # A-shaped non-switch events that carry new_gear:
        for et, ng in (("TOOL_CALL", 2), ("INTENT_BLOCK", 4), ("OUTPUT_VIOLATION", 4),
                       ("UPGRADE_REJECT", 3), ("INTENT_WARN", 4)):
            a.append({"event_type": et, "old_gear": 2, "new_gear": ng, "actor": "human"},
                     memory_gear_source="api")
        c = ck(d)
        self.assertEqual(c["derived_gear"], 2)
        self.assertEqual(c["gear_status"], "from_chain")
        r = dec.decide_from_chain(action="shell", claimed_gear=4)
        self.assertFalse(r.allowed)  # not LET_GO from INTENT_BLOCK's new_gear=4

    def test_verifier_full_scan_ignores_non_switch_new_gear(self):
        d, a, dec = self._fresh("s10_verify")
        a.append({"event_type": "GEAR_SWITCH", "new_gear": 3}, memory_gear_source="api")
        a.append({"event_type": "INTENT_BLOCK", "new_gear": 4}, memory_gear_source="api")
        (d / "ck.json").unlink()  # force cold full verification
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok)
        self.assertEqual(v.derived_gear, 3)
        self.assertEqual(v.gear_status, "from_chain")

    def test_gear_switch_updates(self):
        d, a, dec = self._fresh("s10_switch")
        a.append({"event_type": "GEAR_SWITCH", "old_gear": 2, "new_gear": 3,
                  "gear_name": "ADAPT", "direction": "up"}, memory_gear_source="api")
        self.assertEqual(ck(d)["derived_gear"], 3)
        stp = d / "audit-segments" / "state.json"  # slice 11: top-level follows the switch
        st = json.loads(stp.read_text()); st["current_gear"] = 3; stp.write_text(json.dumps(st))
        r = dec.decide_from_chain(action="adapt")
        self.assertTrue(r.allowed)
        self.assertEqual(r.server_gear, 3)

    def test_invalid_gear_switch_makes_unknown_and_denies(self):
        for bad in (None, 4.5, True, "LET_GO", 6, 0):
            d, a, dec = self._fresh(f"s10_bad_{str(bad).replace('.', '_')}")
            a.append({"event_type": "GEAR_SWITCH", "new_gear": 3}, memory_gear_source="api")
            a.append({"event_type": "GEAR_SWITCH", "new_gear": bad}, memory_gear_source="api")
            c = ck(d)
            self.assertIsNone(c["derived_gear"], bad)
            self.assertEqual(c["gear_status"], "unknown_gear_in_chain")
            r = dec.decide_from_chain(action="observe", claimed_gear=4)
            self.assertFalse(r.allowed, bad)
            self.assertEqual(r.reason, "unknown_or_missing_server_gear")

    def test_v1_checkpoint_not_trusted(self):
        d, a, dec = self._fresh("s10_v1")
        c = ck(d)
        c["version"] = 1
        c["derived_gear"] = 4
        c["gear_status"] = "from_chain"
        (d / "ck.json").write_text(json.dumps(c))
        before = {p.name: p.read_bytes() for p in (d / "audit-segments").glob("segment-*.jsonl")}
        r = dec.decide_from_chain(action="observe")
        self.assertFalse(r.allowed)
        self.assertTrue(r.reason.startswith("audit_append_failed:"))
        after = {p.name: p.read_bytes() for p in (d / "audit-segments").glob("segment-*.jsonl")}
        self.assertEqual(before, after)
        # streaming verifier rebuilds from scratch with the new rule
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok)
        self.assertFalse(v.started_from_checkpoint)
        self.assertEqual(ck(d)["version"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
