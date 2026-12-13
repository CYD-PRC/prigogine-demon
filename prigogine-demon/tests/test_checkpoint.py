"""Checkpoint resume without full replay."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prigogine.derived_state import DerivedState
from prigogine.event_stream import EventStream


class TestCheckpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stream = EventStream(self.root / "stream", segment_max_bytes=10_000)
        self.ckpt_path = self.root / "state" / "checkpoint.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_incremental_gear_and_resume(self):
        self.stream.append("gear.set", {"server_gear": 3, "source": "api"})
        for i in range(20):
            self.stream.append("auth.decision", {"allowed": i % 2 == 0, "i": i})

        state = DerivedState(self.ckpt_path)
        applied = state.catch_up(self.stream)
        self.assertEqual(applied, 21)
        # slice 25: stream gear.set is a claim; the derived server_gear cache stays
        # at its bootstrap value and is never an authorization input.
        self.assertEqual(state.server_gear, 1)
        self.assertEqual(state.state.gear_claim_count, 1)
        self.assertEqual(state.state.last_claimed_gear, 3)
        self.assertEqual(state.state.allowed_count, 10)
        self.assertEqual(state.state.denied_count, 10)
        last_id = state.state.last_event_id
        offsets = dict(state.state.byte_offsets)
        state.save()

        # New events after checkpoint
        self.stream.append("gear.set", {"server_gear": 2, "source": "api"})
        self.stream.append("upstream.absent", {})

        state2 = DerivedState(self.ckpt_path)
        self.assertEqual(state2.state.last_event_id, last_id)
        self.assertEqual(state2.state.byte_offsets, offsets)
        applied2 = state2.catch_up(self.stream)
        self.assertEqual(applied2, 2)
        self.assertEqual(state2.server_gear, 1)
        self.assertEqual(state2.state.gear_claim_count, 2)
        self.assertEqual(state2.state.last_claimed_gear, 2)
        self.assertEqual(state2.state.upstream_absent_count, 1)
        # Prior counts preserved (not recomputed from scratch)
        self.assertEqual(state2.state.allowed_count, 10)

    def test_empty_catch_up_is_zero(self):
        state = DerivedState(self.ckpt_path)
        self.assertEqual(state.catch_up(self.stream), 0)


if __name__ == "__main__":
    unittest.main()
