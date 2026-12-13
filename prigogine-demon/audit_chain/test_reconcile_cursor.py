"""Slice 15 tests: resumable reconcile cursor."""
import json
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
from reconcile_cursor import ResumableReconciler, _self_hash  # noqa: E402
from tick_reconcile import reconcile_ticks  # noqa: E402


class CursorTests(unittest.TestCase):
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
        return d, a, spool, loop

    def rec(self, d):
        return ResumableReconciler(d / "events.json", d / "audit-segments", d / "ck.json",
                                   d / "reconcile.json")

    def fail_work_on(self, a, which):
        orig = a.append
        cnt = {"n": 0}

        def flaky(event, **kw):
            if event is not None and event.get("event_type") == "WORK_DONE":
                cnt["n"] += 1
                if cnt["n"] in which:
                    raise OSError("sim")
            return orig(event, **kw)
        a.append = flaky
        return orig

    def test_resume_scans_only_new_events(self):
        d, a, spool, loop = self.setup_loop("s15_resume", [{"id": "a", "action": "explore"}])
        loop.tick()
        r = self.rec(d)
        o1 = r.run()
        self.assertTrue(o1.trusted, o1.reasons)
        self.assertEqual(o1.events_scanned, 63)  # 60 + AUTH + WORK + POLL
        o2 = r.run()
        self.assertTrue(o2.trusted)
        self.assertTrue(o2.started_from_reconcile_checkpoint)
        self.assertEqual(o2.events_scanned, 0)
        spool.write_text(json.dumps({"id": "b", "action": "explore"}) + "\n")
        loop.tick()
        o3 = r.run()
        self.assertTrue(o3.trusted, o3.reasons)
        self.assertTrue(o3.started_from_reconcile_checkpoint)
        self.assertEqual(o3.events_scanned, 3)

    def test_pending_survives_resume_and_later_completion(self):
        d, a, spool, loop = self.setup_loop("s15_pending", [{"id": "a", "action": "explore"},
                                                            {"id": "b", "action": "explore"}])
        orig = self.fail_work_on(a, {1})
        rs = loop.run(ticks=2)
        a.append = orig
        self.assertEqual([x["status"] for x in rs], ["result_unrecorded", "ok"])
        r = self.rec(d)
        o1 = r.run()
        self.assertEqual(len(o1.incomplete_work), 1)
        o2 = r.run()
        self.assertTrue(o2.started_from_reconcile_checkpoint)
        self.assertEqual(o2.events_scanned, 0)
        self.assertEqual(len(o2.incomplete_work), 1)
        # full rescan gives the same list
        full = reconcile_ticks(d / "events.json", d / "audit-segments", d / "ck.json")
        self.assertEqual(full.incomplete_work, o2.incomplete_work)

    def test_tampered_reconcile_checkpoint_not_trusted(self):
        d, a, spool, loop = self.setup_loop("s15_tamper", [{"id": "a", "action": "explore"}])
        orig = self.fail_work_on(a, {1})
        loop.tick()
        a.append = orig
        r = self.rec(d)
        o1 = r.run()
        self.assertEqual(len(o1.incomplete_work), 1)
        rc_path = d / "reconcile.json"
        rc = json.loads(rc_path.read_text())
        rc["pending_auth"] = []  # hide the incomplete tick, keep old self_sha256
        rc_path.write_text(json.dumps(rc))
        o2 = r.run()
        self.assertFalse(o2.trusted)
        self.assertIn("reconcile_checkpoint_self_hash_mismatch", o2.reasons)
        self.assertTrue(o2.rescan)
        self.assertEqual(len(o2.incomplete_work), 1)  # rescan found it again

    def test_tampered_with_recomputed_self_hash_caught_by_binding(self):
        # binding block hashes tampered, self hash recomputed -> caught by binding vs disk.
        d, a, spool, loop = self.setup_loop("s15_tamper2", [{"id": "a", "action": "explore"}])
        r = self.rec(d)
        r.run()
        rc_path = d / "reconcile.json"
        rc = json.loads(rc_path.read_text())
        n = next(iter(rc["binding"]))
        rc["binding"][n]["block_hashes"][0] = "0" * 64
        rc["self_sha256"] = _self_hash(rc)
        rc_path.write_text(json.dumps(rc))
        o = r.run()
        self.assertFalse(o.trusted)
        self.assertTrue(any("binding_prefix_changed" in x for x in o.reasons), o.reasons)

    def test_chain_middle_rewrite_before_cursor_untrusted(self):
        d, a, spool, loop = self.setup_loop("s15_chain", [{"id": "a", "action": "explore"}])
        loop.tick()
        r = self.rec(d)
        r.run()
        seg = sorted((d / "audit-segments").glob("segment-*.jsonl"))[0]
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        with open(seg, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "runtimX"')
        o = r.run()
        self.assertFalse(o.trusted)

    def test_chain_unchanged(self):
        d, a, spool, loop = self.setup_loop("s15_ro", [{"id": "a", "action": "explore"}])
        loop.tick()
        r = self.rec(d)
        before = chain_bytes(d)
        ck_before = (d / "ck.json").read_bytes()
        r.run()
        r.run()
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual((d / "ck.json").read_bytes(), ck_before)
        self.assertTrue((d / "reconcile.json").exists())

    def test_forged_pending_with_valid_self_hash_is_known_gap(self):
        # Known gap: pending lists are covered only by self_sha256. An editor who also
        # recomputes self_sha256 and leaves the binding intact is NOT detected on resume.
        d, a, spool, loop = self.setup_loop("s15_forge", [{"id": "a", "action": "explore"}])
        orig = self.fail_work_on(a, {1})
        loop.tick()
        a.append = orig
        r = self.rec(d)
        self.assertEqual(len(r.run().incomplete_work), 1)
        rc_path = d / "reconcile.json"
        rc = json.loads(rc_path.read_text())
        rc["pending_auth"] = []
        rc["self_sha256"] = _self_hash(rc)
        rc_path.write_text(json.dumps(rc))
        o = r.run()
        self.assertTrue(o.started_from_reconcile_checkpoint)
        self.assertEqual(o.incomplete_work, [])  # hidden; only a full rescan would reveal it
        full = reconcile_ticks(d / "events.json", d / "audit-segments", d / "ck.json")
        self.assertEqual(len(full.incomplete_work), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
