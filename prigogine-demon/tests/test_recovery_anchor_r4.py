"""R4: an existing appender checkpoint anchors recovery count and tail hash."""
from __future__ import annotations

import copy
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
from streaming_chain import ChainVerifier, GENESIS, _canonical_event_hash
from tests.test_pulled_gets_outcome import _audit_count, _pull_only, _results


class RecoveryAnchorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _chain(self, name):
        chain = Path(self.tmp.name) / name
        subprocess.run([
            sys.executable, str(AC / "gen_chain.py"), "--out", str(chain),
            "--base-events", "20", "--segment-events", "0", "--segments", "1",
        ], check=True, capture_output=True)
        return chain

    def _appender(self, chain):
        return SimpleNamespace(base=chain / "events.json", seg_dir=chain / "audit-segments", ckpt=chain / "ck.json")

    def test_tail_delete_with_anchor_raises(self):
        from audited_decision import AuditBaseUnreadable, _iter_audit_events_with_base
        chain = self._chain("r4_tail")
        ap = self._appender(chain)
        self.assertTrue(ChainVerifier(ap.base, ap.seg_dir, ap.ckpt).verify().ok)
        data = json.loads(ap.base.read_text())
        data["events"] = data["events"][:-1]
        ap.base.write_text(json.dumps(data))
        good_anchor = ap.ckpt.read_bytes()
        with self.assertRaises(AuditBaseUnreadable) as caught:
            list(_iter_audit_events_with_base(ap))
        self.assertIn("anchor", str(caught.exception))
        self.assertEqual(ap.ckpt.read_bytes(), good_anchor)

    def test_self_consistent_replacement_with_old_anchor_raises(self):
        from audited_decision import AuditBaseUnreadable, _iter_audit_events_with_base
        chain = self._chain("r4_replacement")
        ap = self._appender(chain)
        self.assertTrue(ChainVerifier(ap.base, ap.seg_dir, ap.ckpt).verify().ok)
        data = json.loads(ap.base.read_text())
        replacement = copy.deepcopy(data["events"])
        previous = GENESIS
        for event in replacement:
            event["details"]["replacement"] = True
            event["prev_hash"] = previous
            event["hash"] = _canonical_event_hash(event)
            previous = event["hash"]
        data["events"] = replacement
        ap.base.write_text(json.dumps(data))
        with self.assertRaises(AuditBaseUnreadable) as caught:
            list(_iter_audit_events_with_base(ap))
        self.assertIn("anchor", str(caught.exception))

    def test_missing_anchor_keeps_existing_valid_scan(self):
        from audited_decision import _iter_audit_events_with_base
        chain = self._chain("r4_no_anchor")
        ap = self._appender(chain)
        events = list(_iter_audit_events_with_base(ap))
        self.assertEqual(len(events), 20)
        self.assertFalse(ap.ckpt.exists())

    def test_recovery_tail_delete_skips_then_recovers(self):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        self.chain_dir, self.ap = make_chain("r4_recovery_tail")
        self.dec = AuditedGearDecider(self.ap)
        self.b.bind_audit(self.dec)
        _server_switch(self.chain_dir, self.ap, 2)
        self.a.offer_work("tail-delete", action="shell")
        self.b.pull_peers()
        item = _pull_only(self.b)
        decided = self.b.loop._decide(item, 0)
        self.assertEqual(decided["status"], "denied")
        auth_n = _audit_count(self.ap, "AUTH_DECISION")
        from streaming_chain import segment_paths
        path = segment_paths(self.ap.seg_dir)[-1]
        good = path.read_bytes()
        lines = good.splitlines(keepends=True)
        path.write_bytes(b"".join(lines[:-1]))
        for _ in range(2):
            rb = self.b.tick()
            self.assertEqual(rb["recovery"]["status"], "skipped")
            self.assertTrue(str(rb["recovery"]["reason"]).startswith("audit_lookup_failed"))
        self.assertEqual(_results(self.b, "tail-delete"), [])
        path.write_bytes(good)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual([e.payload["outcome"] for e in _results(self.b, "tail-delete")], ["denied"])
        self.assertEqual(_audit_count(self.ap, "AUTH_DECISION"), auth_n)


if __name__ == "__main__":
    unittest.main()
