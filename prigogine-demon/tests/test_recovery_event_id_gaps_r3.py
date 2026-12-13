"""R3: missing middle event_id is unconfirmable, never an invisible decision."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.local_bodies import LocalColony
from tests.test_pulled_gets_outcome import _audit_count, _pull_only, _results


class RecoveryEventIdGapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, name):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        self.chain_dir, self.ap = make_chain(name)
        self.dec = AuditedGearDecider(self.ap)
        self.b.bind_audit(self.dec)
        _server_switch(self.chain_dir, self.ap, 2)
        return self.ap

    def _pull(self, wid):
        self.a.offer_work(wid, action="shell")
        self.b.pull_peers()
        return _pull_only(self.b)

    def test_direct_middle_gap_raises(self):
        from audited_decision import AuditBaseUnreadable, _iter_audit_events_with_base
        chain = Path(self.tmp.name) / "gap-chain"
        subprocess.run([
            sys.executable, str(AC / "gen_chain.py"), "--out", str(chain),
            "--base-events", "20", "--segment-events", "0", "--segments", "1",
        ], check=True, capture_output=True)
        base = chain / "events.json"
        data = json.loads(base.read_text())
        data["events"] = [event for event in data["events"] if event.get("event_id") != 3]
        base.write_text(json.dumps(data))
        before = base.read_bytes()
        with self.assertRaises(AuditBaseUnreadable) as caught:
            list(_iter_audit_events_with_base(SimpleNamespace(base=base, seg_dir=chain / "audit-segments")))
        self.assertIn("event_id gap", str(caught.exception))
        self.assertEqual(base.read_bytes(), before)

    def test_recovery_middle_gap_skips_then_recovers(self):
        ap = self._bind("r3_recovery_gap")
        item = self._pull("middle-gap")
        decided = self.b.loop._decide(item, 0)
        self.assertEqual(decided["status"], "denied")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        good = ap.base.read_bytes()
        data = json.loads(good)
        data["events"] = [event for event in data["events"] if event.get("event_id") != 2]
        ap.base.write_text(json.dumps(data))
        before = ap.base.read_bytes()
        for _ in range(2):
            rb = self.b.tick()
            self.assertEqual(rb["recovery"]["status"], "skipped")
            self.assertTrue(str(rb["recovery"]["reason"]).startswith("audit_lookup_failed"))
        self.assertEqual(_results(self.b, "middle-gap"), [])
        self.assertEqual(ap.base.read_bytes(), before)
        ap.base.write_bytes(good)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual([e.payload["outcome"] for e in _results(self.b, "middle-gap")], ["denied"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_contiguous_chain_still_result_only(self):
        ap = self._bind("r3_contiguous")
        item = self._pull("contiguous")
        decided = self.b.loop._decide(item, 0)
        self.assertEqual(decided["status"], "denied")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)


if __name__ == "__main__":
    unittest.main()
