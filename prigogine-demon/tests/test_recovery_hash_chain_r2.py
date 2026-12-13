"""R2: recovery scans validate self hashes and prev_hash continuity, read-only."""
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
from streaming_chain import _canonical_event_hash
from tests.test_pulled_gets_outcome import _audit_count, _pull_only, _results


class RecoveryHashChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, name, gear=2):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        self.chain_dir, self.ap = make_chain(name)
        self.dec = AuditedGearDecider(self.ap)
        self.b.bind_audit(self.dec)
        _server_switch(self.chain_dir, self.ap, gear)
        return self.ap

    def _pull(self, wid):
        self.a.offer_work(wid, action="shell")
        self.b.pull_peers()
        return _pull_only(self.b)

    def _event_line(self, event_id):
        from streaming_chain import segment_paths
        for path in segment_paths(self.ap.seg_dir):
            for raw in path.read_bytes().splitlines(keepends=True):
                event = json.loads(raw)
                if event.get("event_id") == event_id:
                    return path, raw
        self.fail(f"event {event_id} not found")

    def _assert_bad_chain_skips_then_recovers(self, wid, mutate):
        ap = self._bind("r2_" + wid)
        item = self._pull(wid)
        decided = self.b.loop._decide(item, 0)
        self.assertEqual(decided["status"], "denied")
        aid = decided["event_id"]
        path, raw = self._event_line(aid)
        good = path.read_bytes()
        event = json.loads(raw)
        mutate(event)
        path.write_bytes(good.replace(raw, (json.dumps(event, sort_keys=True) + "\n").encode()))
        auth_n = _audit_count(ap, "AUTH_DECISION")
        before = path.read_bytes()
        for _ in range(2):
            rb = self.b.tick()
            self.assertEqual(rb["recovery"]["status"], "skipped")
            self.assertTrue(str(rb["recovery"]["reason"]).startswith("audit_lookup_failed"))
            self.assertFalse(rb["fenced"])
        self.assertEqual(_results(self.b, wid), [])
        self.assertEqual(path.read_bytes(), before)
        path.write_bytes(good)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual([e.payload["outcome"] for e in _results(self.b, wid)], ["denied"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_self_hash_mismatch_skips_then_recovers(self):
        def mutate(event):
            event["details"]["tampered"] = True
        self._assert_bad_chain_skips_then_recovers("self-hash", mutate)

    def test_prev_hash_mismatch_skips_then_recovers(self):
        def mutate(event):
            event["prev_hash"] = "f" * 64
            event["hash"] = _canonical_event_hash(event)
        self._assert_bad_chain_skips_then_recovers("prev-hash", mutate)

    def test_valid_chain_still_result_only(self):
        ap = self._bind("r2_valid")
        item = self._pull("valid")
        decided = self.b.loop._decide(item, 0)
        self.assertEqual(decided["status"], "denied")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual([e.payload["outcome"] for e in _results(self.b, "valid")], ["denied"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_legacy_termination_exemption_and_no_checkpoint_write(self):
        from audited_decision import _iter_audit_events_with_base
        chain = Path(self.tmp.name) / "legacy-chain"
        subprocess.run([
            sys.executable, str(AC / "gen_chain.py"), "--out", str(chain),
            "--base-events", "20", "--segment-events", "10", "--segments", "2",
            "--legacy-at", "15",
        ], check=True, capture_output=True)
        base = chain / "events.json"
        segments = chain / "audit-segments"
        checkpoint = chain / "does-not-exist.json"
        before = base.read_bytes(), {p: p.read_bytes() for p in segments.glob("*.jsonl")}
        events = list(_iter_audit_events_with_base(SimpleNamespace(base=base, seg_dir=segments)))
        self.assertEqual(len(events), 30)
        self.assertEqual(events[14]["event_type"], "CIRCUIT_BREAKER")
        self.assertFalse(checkpoint.exists())
        self.assertEqual(base.read_bytes(), before[0])
        self.assertEqual({p: p.read_bytes() for p in segments.glob("*.jsonl")}, before[1])


if __name__ == "__main__":
    unittest.main()
