"""Real B _apply (sqlite + mind contract): legacy vs streaming equivalence."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compare_real_apply as cmp  # noqa: E402
import synth_real  # noqa: E402


class RealApplyCase(unittest.TestCase):
    n = 1200
    crash_at = 850
    ckpt = 500

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dd = Path(cls.tmp.name)
        entries, proofs = synth_real.build(cls.n, pad=False)
        cls.log = cls.dd / "log.jsonl"
        synth_real.write_log(cls.log, entries)
        cls.proofs = proofs
        cls.legacy = cls.dd / "legacy"
        cmp.prepare(cls.legacy, cls.log, proofs, cls.n)
        cmp.run_child("legacy", cls.legacy)
        cls.stream = cls.dd / "streaming"
        cmp.prepare(cls.stream, cls.log, proofs, cls.n)
        cmp.run_child("streaming", cls.stream, ckpt_entries=cls.ckpt)
        cls.stream_crash = cls.dd / "streaming-crash"
        cmp.prepare(cls.stream_crash, cls.log, proofs, cls.n)
        cls.crash_run = cmp.run_child("streaming", cls.stream_crash, crash_after=cls.crash_at,
                                      ckpt_entries=cls.ckpt)
        cls.restart_run = cmp.run_child("streaming", cls.stream_crash, ckpt_entries=cls.ckpt)
        cls.legacy_crash = cls.dd / "legacy-crash"
        cmp.prepare(cls.legacy_crash, cls.log, proofs, cls.n)
        cmp.run_child("legacy", cls.legacy_crash, crash_after=cls.crash_at)
        cmp.run_child("legacy", cls.legacy_crash)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_clean_byte_identical_db_and_mind(self):
        c = cmp.compare(self.legacy, self.stream)
        self.assertTrue(c["replica/tasks.db"]["byte_identical"])
        self.assertTrue(c["mind-state.json"]["byte_identical"])
        self.assertEqual(c["applied_index"], {"legacy": self.n, "streaming": self.n})

    def test_mind_state_is_real_committed_authority(self):
        sys.path.insert(0, str(HERE.parent / "source-b"))
        import smmb_mind_contract as mc
        m = json.loads((self.stream / "mind-state.json").read_text())
        self.assertTrue(mc.is_committed(m))
        self.assertEqual(m["sc"]["gear"], 3)

    def test_streaming_crash_replays_within_cadence(self):
        self.assertTrue(self.crash_run["crashed"])
        disk = json.loads((self.stream_crash / "follower-state.json").read_text())
        self.assertEqual(disk["applied_index"], self.n)  # after restart
        replayed = self.restart_run["apply_calls"] - (self.n - self.crash_at)
        self.assertGreater(replayed, 0)
        self.assertLessEqual(replayed, self.ckpt)

    def test_crash_changes_only_task_commands_seq(self):
        for other in (self.stream_crash, self.legacy_crash):
            c = cmp.compare(self.legacy, other)
            self.assertFalse(c["replica/tasks.db"]["byte_identical"])
            self.assertTrue(c["db_logical_identical_ignoring_seq"])
            self.assertTrue(c["mind-state.json"]["byte_identical"])
            self.assertGreater(c["db_diffs"]["task_commands"]["seq_differs"], 0)
            self.assertEqual(c["db_diffs"]["task_commands"]["non_seq_differs"], 0)

    def test_streaming_crash_window_larger_than_legacy(self):
        s = cmp.compare(self.legacy, self.stream_crash)["db_diffs"]["task_commands"]["seq_differs"]
        l = cmp.compare(self.legacy, self.legacy_crash)["db_diffs"]["task_commands"]["seq_differs"]
        self.assertGreater(s, l)

    def test_log_append_only_untouched(self):
        src = self.log.read_bytes()
        for w in (self.legacy, self.stream, self.stream_crash, self.legacy_crash):
            self.assertEqual((w / "follower-log.jsonl").read_bytes(), src)


if __name__ == "__main__":
    unittest.main()
