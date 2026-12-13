"""Body loop: absence is fluctuation; claimed gear ignored; no fence.

Slice 25: without an audit cross-check the server gear is unknown and every
authorization denies; a stream gear.set is only a claim.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from prigogine.body_loop import BodyLoop, FileUpstream
from prigogine.derived_state import DerivedState
from prigogine.event_stream import EventStream


class TestBodyLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stream = EventStream(self.root / "stream")
        self.state = DerivedState(self.root / "checkpoint.json")
        self.spool = self.root / "spool.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _loop(self) -> BodyLoop:
        return BodyLoop(self.stream, self.state, FileUpstream(self.spool))

    def test_absent_upstream_continues_not_fenced(self):
        # No spool file at all
        results = self._loop().run(ticks=3)
        self.assertEqual(len(results), 3)
        for r in results:
            self.assertEqual(r["status"], "continue")
            self.assertEqual(r["reason"], "upstream_absent")
            self.assertFalse(r["fenced"])
        # slice 29: absence is recorded as an edge, once; continued idle ticks do not
        # append again. The loop still continued every tick (checked above).
        self.assertEqual(self.state.state.upstream_absent_count, 1)

    def test_stream_gear_set_does_not_authorize(self):
        # slice 25: a gear.set in the prototype stream (even with source "api") is a
        # claim, not authority. Without an audit cross-check the gear is unknown.
        self.stream.append("gear.set", {"server_gear": 3, "source": "api"})
        self.state.catch_up(self.stream)
        self.spool.write_text(
            json.dumps({"id": "t1", "action": "execute_file", "claimed_gear": 4}) + "\n",
            encoding="utf-8",
        )
        r = self._loop().tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["decision"]["claimed_gear"], 4)
        self.assertIsNone(r["decision"]["server_gear"])
        self.assertFalse(r["decision"]["allowed"])
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertFalse(r["fenced"])

    def test_claimed_high_gear_cannot_authorize_shell(self):
        self.stream.append("gear.set", {"server_gear": 2, "source": "api"})
        self.state.catch_up(self.stream)
        self.spool.write_text(
            json.dumps({"id": "t2", "action": "shell", "claimed_gear": 4}) + "\n",
            encoding="utf-8",
        )
        r = self._loop().tick()
        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["fenced"])
        # slice 25: denied because the gear is unknown (no cross-check), not "below".
        self.assertEqual(r["decision"]["reason"], "unknown_or_missing_server_gear")

if __name__ == "__main__":
    unittest.main()
