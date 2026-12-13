"""Retention window for commit_proofs: safety under crash replay, fail-closed stall."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "real_apply"))
sys.path.insert(0, str(HERE.parent / "source-b"))

import compare_real_apply as cmp  # noqa: E402
import synth_real  # noqa: E402
import window_harness as wh  # noqa: E402
from proof_retention import trim_commit_proofs  # noqa: E402

N = 3000
CKPT = 500


def disk(work: Path) -> dict:
    return json.loads((work / "follower-state.json").read_text())


class TestTrimRule(unittest.TestCase):
    def test_keeps_index_greater_than_applied_minus_w(self):
        st = {"applied_index": 2000, "commit_proofs": {str(i): {"entry_index": i} for i in range(1, 3001)}}
        trim_commit_proofs(st, 1000)
        ks = sorted(int(k) for k in st["commit_proofs"])
        self.assertEqual(ks[0], 1001)  # floor = 1000, keep > 1000
        self.assertEqual(ks[-1], 3000)

    def test_non_numeric_keys_kept(self):
        st = {"applied_index": 50, "commit_proofs": {"x": {}, "1": {}}}
        trim_commit_proofs(st, 0)
        self.assertIn("x", st["commit_proofs"])
        self.assertNotIn("1", st["commit_proofs"])


class TestCrashReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dd = Path(cls.tmp.name)
        e, p = synth_real.build(N, pad=False)
        cls.log = cls.dd / "log.jsonl"
        synth_real.write_log(cls.log, e)
        cls.proofs = p
        (cls.dd / "leader.json").write_text(json.dumps(p))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def scenario(self, label, window, crash_after, leader=False):
        work = self.dd / label
        cmp.prepare(work, self.log, self.proofs, N)
        args = ["--work", str(work), "--window", str(window), "--crash-after", str(crash_after),
                "--ckpt-entries", str(CKPT)]
        r1 = wh.run(args)
        after = disk(work)
        args2 = ["--work", str(work), "--window", str(window), "--ckpt-entries", str(CKPT)]
        if leader:
            args2 += ["--leader-resend", str(self.dd / "leader.json")]
        r2 = wh.run(args2)
        return work, r1, after, r2

    def test_windows_ge_zero_survive_crash_replay(self):
        # crash_after 2500 = cadence boundary (worst case distance 500)
        for w in (0, 100, 1000):
            for crash_after in (2350, 2500):
                with self.subTest(window=w, crash_after=crash_after):
                    work, r1, after, r2 = self.scenario(f"ok-{w}-{crash_after}", w, crash_after)
                    self.assertTrue(r1["crashed"])
                    self.assertIsNone(r2["error"])
                    self.assertEqual(r2["applied_index_in_memory"], N)
                    ks = [int(k) for k in after["commit_proofs"]]
                    floor = int(after["applied_index"]) - w
                    self.assertTrue(all(k > floor for k in ks))
                    # forward range needed for replay is present on disk
                    self.assertIn(int(after["applied_index"]) + 1, ks)

    def test_leader_resend_does_not_regrow_state(self):
        work, r1, after, r2 = self.scenario("leader", 1000, 2350, leader=True)
        self.assertIsNone(r2["error"])
        self.assertEqual(r2["proofs_on_disk"], 1000)

    def test_forward_proofs_removed_fail_closed_and_stall(self):
        """Proofs for the replay range missing -> error on every retry, applied stuck."""
        work = self.dd / "stall"
        cmp.prepare(work, self.log, self.proofs, N)
        mod = cmp.load_module("sf_stall", cmp.FOLLOWERS / "follower_streaming.py")
        cmp.bind(mod, work)
        st = mod._load_state()
        st["applied_index"] = 2000
        for k in range(2001, 2101):
            st["commit_proofs"].pop(str(k), None)
        mod._save_state(st)
        errors = []
        for _ in range(3):
            mod._STREAMING_APPLIER = None
            s = mod._load_state()
            try:
                mod._apply_local_committed(s)
                errors.append(None)
            except Exception as ex:
                errors.append(f"{type(ex).__name__}: {ex}")
        self.assertEqual(errors, ["ValueError: commit_proof_index_mismatch"] * 3)
        self.assertEqual(disk(work)["applied_index"], 2000)

    def test_applied_index_rolled_back_after_trim_stalls(self):
        """Trimmed at applied=3000 with W=1000, then applied_index reset to 1500 -> stall."""
        work = self.dd / "rollback"
        cmp.prepare(work, self.log, self.proofs, N)
        mod = cmp.load_module("sf_rb", cmp.FOLLOWERS / "follower_streaming.py")
        cmp.bind(mod, work)
        st = mod._load_state()
        mod._STREAMING_APPLIER = None
        mod._apply_local_committed(st)
        trim_commit_proofs(st, 1000)
        st["applied_index"] = 1500
        st.pop("apply_cursor", None)
        mod._save_state(st)
        mod._STREAMING_APPLIER = None
        s = mod._load_state()
        with self.assertRaises(ValueError) as cx:
            mod._apply_local_committed(s)
        self.assertIn("commit_proof", str(cx.exception))
        self.assertLess(s["applied_index"], N)


class TestUncommittedTail(unittest.TestCase):
    def test_proofs_for_uncommitted_tail_kept_then_applied(self):
        """commit_index behind log tip: tail proofs kept; later commit applies them."""
        with tempfile.TemporaryDirectory() as tmp:
            dd = Path(tmp)
            e, p = synth_real.build(N, pad=False)
            log = dd / "log.jsonl"
            synth_real.write_log(log, e)
            work = dd / "tail"
            cmp.prepare(work, log, p, N)
            st = disk(work)
            st["commit_index"] = 1500
            work.joinpath("follower-state.json").write_text(json.dumps(st))
            r1 = wh.run(["--work", str(work), "--window", "1000"])
            self.assertIsNone(r1["error"])
            d1 = disk(work)
            self.assertEqual(d1["applied_index"], 1500)
            ks = sorted(int(k) for k in d1["commit_proofs"])
            self.assertEqual((ks[0], ks[-1]), (501, 3000))  # includes uncommitted 1501..3000
            d1["commit_index"] = N
            work.joinpath("follower-state.json").write_text(json.dumps(d1))
            r2 = wh.run(["--work", str(work), "--window", "1000"])
            self.assertIsNone(r2["error"])
            self.assertEqual(disk(work)["applied_index"], N)


if __name__ == "__main__":
    unittest.main()
