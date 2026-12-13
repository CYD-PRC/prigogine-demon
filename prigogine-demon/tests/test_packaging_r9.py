"""R9: top-level compatibility modules remain importable after packaging."""
from __future__ import annotations

import unittest


class PackagingCompatibilityTests(unittest.TestCase):
    def test_mind_contract_loads_and_hashes(self):
        import smmb_mind_contract as contract
        self.assertEqual(contract.SCHEMA, "smmb.mind_state.v1")
        value = {
            "mind_epoch": 1, "leader": "server-a-01", "term": 1,
            "commit_index": 1,
            "sc": {"dynamic_sc": 1.0, "gear": 2, "policy_mode": "normal"},
        }
        self.assertEqual(len(contract.authority_digest(value)), 64)

    def test_streaming_apply_dataclasses_load(self):
        from streaming_apply import ApplyStats, StreamingCommittedApplier
        stats = ApplyStats()
        self.assertEqual(stats.start_offset, 0)
        self.assertIsNotNone(StreamingCommittedApplier)


if __name__ == "__main__":
    unittest.main()
