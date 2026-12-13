"""Slice 18: unit tests for observe_cross_checked_gear (read-only gear display)."""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_incremental_append import make_chain, chain_bytes  # noqa: E402
from audited_decision import observe_cross_checked_gear  # noqa: E402
from streaming_chain import segment_paths  # noqa: E402


def snapshot(d: Path) -> dict:
    out = {}
    for p in [d / "events.json", d / "ck.json"] + list((d / "audit-segments").iterdir()):
        if not p.exists():
            out[str(p.relative_to(d))] = None
            continue
        st = p.stat()
        out[str(p.relative_to(d))] = (p.read_bytes(), st.st_mtime_ns, st.st_ino)
    return out


def set_state(d, **kv):
    p = d / "audit-segments" / "state.json"
    st = json.loads(p.read_text())
    for k, v in kv.items():
        if v is ...:
            st.pop(k, None)
        else:
            st[k] = v
    p.write_text(json.dumps(st))


class ObserveGearTests(unittest.TestCase):
    def fresh(self, name):
        return make_chain(name)

    def assert_readonly(self, d, a):
        before = snapshot(d)
        res = observe_cross_checked_gear(a)
        self.assertEqual(snapshot(d), before)
        return res

    def test_agree_returns_cross_checked_gear(self):
        d, a = self.fresh("s18_agree")
        g, origin = self.assert_readonly(d, a)
        self.assertEqual(g, 2)
        self.assertEqual(origin, "cross_checked:segment_state")

    def test_unverified_suffix_unknown(self):
        d, a = self.fresh("s18_suffix")
        old_ck = (d / "ck.json").read_bytes()
        a.append({"event_type": "GEAR_SWITCH", "new_gear": 3}, memory_gear_source="api")
        (d / "ck.json").write_bytes(old_ck)  # checkpoint lags behind disk
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertIn(origin, ("unverified_suffix", "unverified_suffix_or_tail_changed"))

    def test_chain_vs_top_level_mismatch_unknown(self):
        d, a = self.fresh("s18_mismatch")
        set_state(d, current_gear=3)
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertTrue(origin.startswith("gear_mismatch:chain=2,top=3"), origin)

    def test_checkpoint_verification_failed_unknown(self):
        d, a = self.fresh("s18_ckfail")
        c = json.loads((d / "ck.json").read_text())
        c["verified_ok"] = False
        (d / "ck.json").write_text(json.dumps(c))
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertEqual(origin, "audit_checkpoint_records_failed_verification")

    def test_checkpoint_missing_or_corrupt_unknown(self):
        d, a = self.fresh("s18_ckmissing")
        (d / "ck.json").write_text("{bad")
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertEqual(origin, "audit_checkpoint_missing_or_invalid")
        (d / "ck.json").unlink()
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertEqual(origin, "audit_checkpoint_missing_or_invalid")

    def test_unreadable_state_unknown(self):
        d, a = self.fresh("s18_state")
        (d / "audit-segments" / "state.json").write_text("{broken")
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertEqual(origin, "top_level_unreadable:segment_state")

    def test_top_level_missing_or_illegal_unknown(self):
        d, a = self.fresh("s18_topmissing")
        set_state(d, current_gear=...)
        # base tail still has current_gear=3 in synthetic base -> overlay absent, base used
        g, origin = observe_cross_checked_gear(a)
        # base says 3, chain says 2 -> mismatch, unknown either way
        self.assertIsNone(g)
        d, a = self.fresh("s18_topillegal")
        set_state(d, current_gear=4.5)
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertEqual(origin, "top_level_illegal:segment_state")

    def test_tail_tampered_unknown(self):
        d, a = self.fresh("s18_tail")
        last = segment_paths(d / "audit-segments")[-1]
        data = last.read_bytes()
        pos = data.rfind(b'"actor": "runtime"')
        with open(last, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "runtimX"')
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertTrue(origin.startswith("tail_anchor_"), origin)

    def test_inode_changed_or_shrunk_unknown(self):
        d, a = self.fresh("s18_inode")
        last = segment_paths(d / "audit-segments")[-1]
        tmp = last.with_suffix(".copy")
        tmp.write_bytes(last.read_bytes())
        os.replace(tmp, last)
        g, origin = self.assert_readonly(d, a)
        self.assertIsNone(g)
        self.assertTrue(origin.startswith("inode_changed"), origin)



class ObserveLockSlice19Tests(unittest.TestCase):
    def test_missing_lock_not_created(self):
        d, a = make_chain("s19_nolock")
        if a.lock_path.exists():
            a.lock_path.unlink()
        before = snapshot(d)
        g, origin = observe_cross_checked_gear(a)
        self.assertFalse(a.lock_path.exists())
        self.assertEqual(g, 2, origin)
        self.assertEqual(snapshot(d), before)

    def test_missing_lock_unknown_results_stay_unknown(self):
        d, a = make_chain("s19_nolock_bad")
        a.append({"event_type": "GEAR_SWITCH", "new_gear": 3}, memory_gear_source="api")
        # append created the lock; remove it and lag the checkpoint
        old_ck = (d / "ck.json").read_bytes()
        a2_ok = True
        a.lock_path.unlink()
        (d / "ck.json").write_bytes(old_ck)
        g, origin = observe_cross_checked_gear(a)
        self.assertIsNone(g)
        self.assertFalse(a.lock_path.exists())

    def test_no_lock_unstable_snapshot_unknown(self):
        import audited_decision as ad
        d, a = make_chain("s19_unstable")
        if a.lock_path.exists():
            a.lock_path.unlink()
        orig = ad._observe_locked

        def racing(appender):
            r = orig(appender)
            with open(appender.ckpt, "ab") as fh:
                fh.write(b" ")  # concurrent change to checkpoint during read
            return r
        ad._observe_locked = racing
        try:
            g, origin = observe_cross_checked_gear(a)
        finally:
            ad._observe_locked = orig
        self.assertIsNone(g)
        self.assertEqual(origin, "no_lock_snapshot_unstable")
        self.assertFalse(a.lock_path.exists())

    def test_no_lock_but_lock_appears_unknown(self):
        import audited_decision as ad
        d, a = make_chain("s19_lockappears")
        if a.lock_path.exists():
            a.lock_path.unlink()
        orig = ad._observe_locked

        def racing(appender):
            r = orig(appender)
            appender.lock_path.touch()  # a writer started and created the lock
            return r
        ad._observe_locked = racing
        try:
            g, origin = observe_cross_checked_gear(a)
        finally:
            ad._observe_locked = orig
        # slice 19 retry: lock appeared -> re-read under shared lock on that lock
        self.assertEqual(g, 2, origin)
        self.assertEqual(origin, "cross_checked:segment_state")

    def test_no_lock_but_lock_keeps_appearing_unknown(self):
        import audited_decision as ad
        d, a = make_chain("s19_lockflap")
        if a.lock_path.exists():
            a.lock_path.unlink()
        orig = ad._observe_locked

        def racing(appender):
            r = orig(appender)
            if appender.lock_path.exists():
                appender.lock_path.unlink()
            else:
                appender.lock_path.touch()
            return r
        ad._observe_locked = racing
        try:
            g, origin = observe_cross_checked_gear(a)
        finally:
            ad._observe_locked = orig
        self.assertIsNone(g)
        self.assertIn(origin, ("no_lock_snapshot_unstable", "lock_replaced_during_observe"))

    def test_existing_lock_coordinates_with_exclusive_writer(self):
        import fcntl
        import threading
        import time
        d, a = make_chain("s19_coord")
        a.append({"event_type": "POLL_OK", "details": {}}, memory_gear_source="api")
        self.assertTrue(a.lock_path.exists())
        lf = open(a.lock_path, "r+b")
        fcntl.flock(lf, fcntl.LOCK_EX)
        done = threading.Event()
        out = {}

        def run():
            out["r"] = observe_cross_checked_gear(a)
            done.set()
        t = threading.Thread(target=run)
        t.start()
        time.sleep(0.3)
        self.assertFalse(done.is_set(), "observe must wait for exclusive lock holder")
        fcntl.flock(lf, fcntl.LOCK_UN)
        lf.close()
        t.join(5)
        self.assertTrue(done.is_set())
        self.assertEqual(out["r"][0], 2, out)

    def test_existing_lock_chain_checkpoint_unchanged(self):
        d, a = make_chain("s19_locked_ro")
        a.append({"event_type": "POLL_OK", "details": {}}, memory_gear_source="api")
        lock_before = (a.lock_path.read_bytes(), a.lock_path.stat().st_mtime_ns)
        before = snapshot(d)
        g, origin = observe_cross_checked_gear(a)
        self.assertEqual(g, 2, origin)
        self.assertEqual(snapshot(d), before)
        self.assertEqual((a.lock_path.read_bytes(), a.lock_path.stat().st_mtime_ns), lock_before)

    def test_lock_replaced_during_observe_unknown(self):
        import audited_decision as ad
        d, a = make_chain("s19_lockrepl")
        a.append({"event_type": "POLL_OK", "details": {}}, memory_gear_source="api")
        orig = ad._observe_locked

        def racing(appender):
            r = orig(appender)
            tmp = appender.lock_path.with_name(appender.lock_path.name + ".new")
            tmp.write_bytes(b"")
            os.replace(tmp, appender.lock_path)
            return r
        ad._observe_locked = racing
        try:
            g, origin = observe_cross_checked_gear(a)
        finally:
            ad._observe_locked = orig
        self.assertIsNone(g)
        self.assertEqual(origin, "lock_replaced_during_observe")


if __name__ == "__main__":
    unittest.main(verbosity=2)
