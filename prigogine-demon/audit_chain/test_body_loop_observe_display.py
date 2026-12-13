"""Slice 20: body_loop upstream-absent display under slice-19 observe origins."""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (str(HERE), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.body_loop import BodyLoop, FileUpstream  # noqa: E402
from prigogine.derived_state import DerivedState  # noqa: E402
from prigogine.event_stream import EventStream  # noqa: E402
from test_incremental_append import make_chain  # noqa: E402
from test_observe_gear import snapshot  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
import audited_decision as ad  # noqa: E402


class AbsentDisplaySlice20Tests(unittest.TestCase):
    def _setup(self, name):
        d, a = make_chain(name)
        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text("")  # empty spool -> upstream absent
        loop = BodyLoop(stream, state, FileUpstream(spool), body_id="body-test",
                        audit_decider=AuditedGearDecider(a))
        return d, a, state, loop

    def _with_racing_observe(self, mutate):
        orig = ad._observe_locked

        def racing(appender):
            r = orig(appender)
            mutate(appender)
            return r
        ad._observe_locked = racing
        return orig

    def _assert_unknown_display(self, r, origin):
        self.assertEqual(r["status"], "continue")
        self.assertEqual(r["reason"], "upstream_absent")
        self.assertFalse(r["fenced"])
        self.assertIsNone(r["server_gear"])
        self.assertEqual(r["server_gear_display"], "unknown")
        self.assertEqual(r["server_gear_origin"], origin)
        self.assertNotEqual(r["server_gear"], 1)
        self.assertNotEqual(r["server_gear_display"], 1)

    def test_baseline_absent_display_cross_checked(self):
        d, a, state, loop = self._setup("s20_base")
        r = loop.tick()
        self.assertEqual(r["server_gear"], 2)
        self.assertEqual(r["server_gear_display"], 2)

    def test_no_lock_snapshot_unstable_display_unknown(self):
        d, a, state, loop = self._setup("s20_unstable")
        if a.lock_path.exists():
            a.lock_path.unlink()

        def mutate(appender):
            with open(appender.ckpt, "ab") as fh:
                fh.write(b" ")
        orig = self._with_racing_observe(mutate)
        try:
            r = loop.tick()
        finally:
            ad._observe_locked = orig
        self._assert_unknown_display(r, "no_lock_snapshot_unstable")
        self.assertFalse(a.lock_path.exists(), "observe must not create the lock")
        # slice-1 derived state default stays 1 internally, but is not displayed
        self.assertEqual(state.server_gear, 1)

    def test_lock_replaced_during_observe_display_unknown(self):
        d, a, state, loop = self._setup("s20_lockrepl")
        a.append({"event_type": "POLL_OK", "details": {}}, memory_gear_source="api")
        self.assertTrue(a.lock_path.exists())

        def mutate(appender):
            tmp = appender.lock_path.with_name(appender.lock_path.name + ".new")
            tmp.write_bytes(b"")
            os.replace(tmp, appender.lock_path)
        orig = self._with_racing_observe(mutate)
        try:
            r = loop.tick()
        finally:
            ad._observe_locked = orig
        self._assert_unknown_display(r, "lock_replaced_during_observe")
        self.assertEqual(state.server_gear, 1)

    def test_no_lock_flapping_display_unknown(self):
        d, a, state, loop = self._setup("s20_flap")
        if a.lock_path.exists():
            a.lock_path.unlink()

        def mutate(appender):
            if appender.lock_path.exists():
                appender.lock_path.unlink()
            else:
                appender.lock_path.touch()
        orig = self._with_racing_observe(mutate)
        try:
            r = loop.tick()
        finally:
            ad._observe_locked = orig
        self.assertEqual(r["server_gear_display"], "unknown")
        self.assertIsNone(r["server_gear"])
        self.assertIn(r["server_gear_origin"],
                      ("no_lock_snapshot_unstable", "lock_replaced_during_observe"))

    def test_absent_tick_does_not_change_audit_chain_or_checkpoint(self):
        d, a, state, loop = self._setup("s20_ro")
        before = snapshot(d)
        r = loop.tick()
        self.assertEqual(r["server_gear"], 2)
        self.assertEqual(snapshot(d), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
