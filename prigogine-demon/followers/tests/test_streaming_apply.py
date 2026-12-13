"""Equivalence with B's legacy _apply_local_committed, resume, append-only."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLLOWERS = HERE.parent
sys.path.insert(0, str(FOLLOWERS))
sys.path.insert(0, str(FOLLOWERS / "source-b"))

from streaming_apply import CURSOR_KEY, StreamingCommittedApplier, atomic_save_json  # noqa: E402
from synth import write_log  # noqa: E402


def load_legacy_module():
    spec = importlib.util.spec_from_file_location(
        "follower_legacy_src", FOLLOWERS / "source-b" / "follower.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Recorder:
    def __init__(self, fail_at: int | None = None):
        self.calls: list[tuple[int, int, dict]] = []
        self.fail_at = fail_at

    def __call__(self, entry, commit_index, proof):
        idx = int(entry.get("index") or 0)
        if self.fail_at is not None and idx == self.fail_at:
            raise RuntimeError(f"apply failed at {idx}")
        self.calls.append((idx, commit_index, dict(proof)))

    @property
    def indices(self):
        return [c[0] for c in self.calls]


class Saver:
    def __init__(self, path: Path):
        self.path = path
        self.count = 0

    def __call__(self, state):
        self.count += 1
        atomic_save_json(self.path, state)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.log = self.root / "follower-log.jsonl"
        self.state_path = self.root / "follower-state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_legacy(self, state: dict, recorder: Recorder):
        legacy = load_legacy_module()
        legacy.LOG = self.log
        legacy.STATE = self.state_path
        legacy.ROOT = self.root
        legacy._apply = recorder
        saves = {"n": 0}
        orig_save = legacy._save_state

        def counting(s):
            saves["n"] += 1
            orig_save(s)

        legacy._save_state = counting
        legacy._apply_local_committed(state)
        return saves["n"]


class TestEquivalence(Base):
    def test_same_apply_sequence_as_legacy(self):
        write_log(self.log, 300, blank_every=7, bad_every=11)
        base = {"term": 1, "last_index": 300, "commit_index": 250, "applied_index": 40,
                "commit_proofs": {"100": {"entry_index": 100}}}
        s_old = json.loads(json.dumps(base))
        s_new = json.loads(json.dumps(base))
        r_old, r_new = Recorder(), Recorder()
        self.run_legacy(s_old, r_old)
        applier = StreamingCommittedApplier(self.log, r_new, Saver(self.state_path))
        applier(s_new)
        self.assertEqual(r_old.calls, r_new.calls)
        self.assertEqual(r_new.indices, list(range(41, 251)))
        self.assertEqual(s_old["applied_index"], s_new["applied_index"])

    def test_uncommitted_then_commit_advances(self):
        write_log(self.log, 50)
        state = {"commit_index": 20, "applied_index": 0}
        rec = Recorder()
        applier = StreamingCommittedApplier(self.log, rec, Saver(self.state_path))
        applier(state)
        self.assertEqual(rec.indices, list(range(1, 21)))
        st = applier(state)
        self.assertTrue(st.fast_path)  # nothing new, commit unchanged
        state["commit_index"] = 35
        st = applier(state)
        self.assertFalse(st.fast_path)
        self.assertEqual(rec.indices, list(range(1, 36)))
        self.assertLess(st.bytes_read, self.log.stat().st_size)  # resumed mid-log

    def test_apply_failure_stops_and_does_not_advance(self):
        write_log(self.log, 30)
        s_old = {"commit_index": 30, "applied_index": 0}
        s_new = {"commit_index": 30, "applied_index": 0}
        r_old, r_new = Recorder(fail_at=10), Recorder(fail_at=10)
        with self.assertRaises(RuntimeError):
            self.run_legacy(s_old, r_old)
        applier = StreamingCommittedApplier(self.log, r_new, Saver(self.state_path))
        with self.assertRaises(RuntimeError):
            applier(s_new)
        self.assertEqual(s_old["applied_index"], 9)
        self.assertEqual(s_new["applied_index"], 9)
        # retry succeeds from 10 for both
        r_old.fail_at = None
        r_new.fail_at = None
        r_old._apply_fn = r_old  # keep same recorder objects
        n_old, n_new = len(r_old.calls), len(r_new.calls)
        self.run_legacy(s_old, r_old)
        applier(s_new)
        r_old2 = Recorder(); r_old2.calls = r_old.calls[n_old:]
        r_new2 = Recorder(); r_new2.calls = r_new.calls[n_new:]
        self.assertEqual(r_old2.indices, r_new2.indices)
        self.assertEqual(r_new2.indices[0], 10)


class TestCheckpointResume(Base):
    def test_restart_resumes_from_cursor(self):
        write_log(self.log, 400)
        saver = Saver(self.state_path)
        state = {"commit_index": 400, "applied_index": 0}
        rec1 = Recorder(fail_at=301)  # simulate crash during apply of 301
        a1 = StreamingCommittedApplier(self.log, rec1, saver,
                                       save_every_applied=50, save_every_seconds=1e9)
        with self.assertRaises(RuntimeError):
            a1(state)
        on_disk = json.loads(self.state_path.read_text())
        self.assertIn(CURSOR_KEY, on_disk)
        self.assertEqual(on_disk["applied_index"], 300)  # persisted at cadence boundary
        self.assertGreater(on_disk[CURSOR_KEY]["offset"], 0)

        # "restart": reload state from disk with a fresh applier
        state2 = json.loads(self.state_path.read_text())
        rec2 = Recorder()
        a2 = StreamingCommittedApplier(self.log, rec2, Saver(self.state_path))
        st = a2(state2)
        self.assertEqual(st.start_offset, on_disk[CURSOR_KEY]["offset"])
        self.assertEqual(rec2.indices, list(range(301, 401)))
        self.assertEqual(state2["applied_index"], 400)
        # read only the tail, not the whole log
        self.assertLess(st.bytes_read, self.log.stat().st_size * 0.30)

    def test_bounded_save_cadence(self):
        write_log(self.log, 1000)
        saver = Saver(self.state_path)
        state = {"commit_index": 1000, "applied_index": 0}
        a = StreamingCommittedApplier(self.log, Recorder(), saver,
                                      save_every_applied=250, save_every_seconds=1e9)
        st = a(state)
        # 1000/250 = 4 cadence saves + final; legacy would save 1000 times
        self.assertLessEqual(st.state_saves, 5)
        legacy_saves = self.run_legacy({"commit_index": 1000, "applied_index": 0}, Recorder())
        self.assertEqual(legacy_saves, 1000)

    def test_crash_window_reapplies_at_most_cadence(self):
        write_log(self.log, 600)
        state = {"commit_index": 600, "applied_index": 0}
        rec = Recorder(fail_at=520)
        a = StreamingCommittedApplier(self.log, rec, Saver(self.state_path),
                                      save_every_applied=100, save_every_seconds=1e9)
        with self.assertRaises(RuntimeError):
            a(state)
        state2 = json.loads(self.state_path.read_text())
        rec2 = Recorder()
        StreamingCommittedApplier(self.log, rec2, Saver(self.state_path))(state2)
        replayed = [i for i in rec2.indices if i <= 519]
        self.assertLess(len(replayed), 100)


class TestCursorSafety(Base):
    def test_log_replaced_resets_cursor_but_keeps_applied(self):
        write_log(self.log, 100)
        state = {"commit_index": 100, "applied_index": 0}
        StreamingCommittedApplier(self.log, Recorder(), Saver(self.state_path))(state)
        # replace file with new inode (e.g. restored from backup)
        new = self.root / "new.jsonl"
        write_log(new, 120)
        os.replace(new, self.log)
        state["commit_index"] = 120
        rec = Recorder()
        st = StreamingCommittedApplier(self.log, rec, Saver(self.state_path))(state)
        self.assertEqual(st.cursor_reset, "log_inode_changed")
        self.assertEqual(st.start_offset, 0)
        self.assertEqual(rec.indices, list(range(101, 121)))

    def test_partial_trailing_line_not_consumed(self):
        write_log(self.log, 10)
        with open(self.log, "ab") as fh:
            fh.write(b'{"index": 11, "payl')  # torn append
        state = {"commit_index": 20, "applied_index": 0}
        rec = Recorder()
        a = StreamingCommittedApplier(self.log, rec, Saver(self.state_path))
        st = a(state)
        self.assertTrue(st.stopped_at_partial_line)
        self.assertEqual(rec.indices, list(range(1, 11)))
        with open(self.log, "ab") as fh:
            fh.write(b'oad": {}}\n')  # completes entry 11
        a(state)
        self.assertEqual(rec.indices, list(range(1, 12)))

    def test_append_only_log_untouched(self):
        write_log(self.log, 200)
        before = self.log.read_bytes()
        state = {"commit_index": 150, "applied_index": 0}
        a = StreamingCommittedApplier(self.log, Recorder(), Saver(self.state_path))
        a(state)
        state["commit_index"] = 200
        a(state)
        self.assertEqual(self.log.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
