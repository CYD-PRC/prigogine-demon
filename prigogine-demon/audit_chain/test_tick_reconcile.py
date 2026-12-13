"""Slice 14 tests: read-only tick reconciliation."""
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
from test_incremental_append import make_chain, chain_bytes  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
from streaming_chain import ChainVerifier  # noqa: E402
from tick_reconcile import reconcile_ticks  # noqa: E402


class ReconcileTests(unittest.TestCase):
    def setup_loop(self, name, items):
        d, a = make_chain(name)
        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text("".join(json.dumps(i) + "\n" for i in items))
        loop = BodyLoop(stream, state, FileUpstream(spool), body_id="body-test",
                        audit_decider=AuditedGearDecider(a), audit_results=True)
        return d, a, loop

    def rec(self, d, **kw):
        return reconcile_ticks(d / "events.json", d / "audit-segments", d / "ck.json", **kw)

    def test_complete_tick_not_listed(self):
        d, a, loop = self.setup_loop("s14_complete", [{"id": "t1", "action": "explore"}])
        r = loop.tick()
        self.assertEqual(r["status"], "ok")
        out = self.rec(d)
        self.assertTrue(out.trusted, out.reasons)
        self.assertEqual(out.incomplete_work, [])
        self.assertEqual(out.work_without_poll, [])

    def test_authorized_without_work_listed(self):
        d, a, loop = self.setup_loop("s14_nowork", [{"id": "t2", "action": "explore"}])
        orig = a.append
        calls = {"n": 0}

        def flaky(event, **kw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("result append failure")
            return orig(event, **kw)
        a.append = flaky
        r = loop.tick()
        a.append = orig
        self.assertEqual(r["status"], "result_unrecorded")
        out = self.rec(d)
        self.assertTrue(out.trusted, out.reasons)
        self.assertEqual(len(out.incomplete_work), 1)
        self.assertEqual(out.incomplete_work[0]["auth_event_id"], r["audit_event_id"])
        self.assertEqual(out.incomplete_work[0]["action"], "explore")

    def test_work_without_poll_listed_separately(self):
        d, a, loop = self.setup_loop("s14_nopoll", [{"id": "t3", "action": "explore"}])
        orig = a.append
        calls = {"n": 0}

        def flaky(event, **kw):
            calls["n"] += 1
            if calls["n"] == 3:
                raise OSError("poll failure")
            return orig(event, **kw)
        a.append = flaky
        loop.tick()
        a.append = orig
        out = self.rec(d)
        self.assertEqual(out.incomplete_work, [])
        self.assertEqual(len(out.work_without_poll), 1)

    def test_denied_auth_not_listed(self):
        d, a, loop = self.setup_loop("s14_denied", [{"id": "t4", "action": "shell", "claimed_gear": 4}])
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        out = self.rec(d)
        self.assertTrue(out.trusted)
        self.assertEqual(out.incomplete_work, [])

    def test_chain_bytes_unchanged(self):
        d, a, loop = self.setup_loop("s14_ro", [{"id": "t5", "action": "explore"}])
        loop.tick()
        before = chain_bytes(d)
        ck_before = (d / "ck.json").read_bytes()
        stats_before = {p: p.stat().st_mtime_ns for p in [d / "events.json", d / "ck.json"] + list((d / "audit-segments").iterdir())}
        self.rec(d)
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual((d / "ck.json").read_bytes(), ck_before)
        stats_after = {p: p.stat().st_mtime_ns for p in stats_before}
        self.assertEqual(stats_before, stats_after)

    def test_link_requires_hash_not_only_id(self):
        d, a, loop = self.setup_loop("s14_link", [{"id": "t6", "action": "explore"}])
        orig = a.append
        calls = {"n": 0}

        def flaky(event, **kw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("x")
            return orig(event, **kw)
        a.append = flaky
        r = loop.tick()
        a.append = orig
        # a WORK_DONE that names the auth id but a wrong auth_hash must not complete it
        a.append({"event_type": "WORK_DONE", "actor": "x",
                  "details": {"auth_event_id": r["audit_event_id"], "auth_hash": "f" * 64}},
                 memory_gear_source="api")
        out = self.rec(d)
        self.assertEqual(len(out.incomplete_work), 1)
        self.assertEqual(len(out.orphan_results), 1)

    def test_middle_rewrite_untrusted(self):
        d, a, loop = self.setup_loop("s14_mid", [{"id": "t7", "action": "explore"}])
        loop.tick()
        seg = sorted((d / "audit-segments").glob("segment-*.jsonl"))[0]
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        with open(seg, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "runtimX"')
        out = self.rec(d)
        self.assertFalse(out.trusted)
        self.assertTrue(any(x.startswith("prefix_changed") for x in out.reasons), out.reasons)

    def test_unverified_suffix_reported_not_interpreted(self):
        d, a, loop = self.setup_loop("s14_suffix", [{"id": "t8", "action": "explore"}])
        old_ck = (d / "ck.json").read_bytes()
        loop.tick()  # complete tick written after old checkpoint
        (d / "ck.json").write_bytes(old_ck)
        out = self.rec(d)
        self.assertTrue(out.unverified_suffix_bytes)
        self.assertEqual(out.incomplete_work, [])

    def test_pending_overflow_untrusted(self):
        items = [{"id": f"t{i}", "action": "explore"} for i in range(3)]
        d, a, loop = self.setup_loop("s14_overflow", items)
        orig = a.append

        def flaky(event, **kw):
            if event is not None and event.get("event_type") == "WORK_DONE":
                raise OSError("x")
            return orig(event, **kw)
        a.append = flaky
        loop.run(ticks=3)
        a.append = orig
        out = self.rec(d, max_pending=2)
        self.assertFalse(out.trusted)
        self.assertIn("pending_overflow", out.reasons)


if __name__ == "__main__":
    unittest.main(verbosity=2)
