"""Slice 21: side-current validator + reconcile discard (Prigogine Demon)."""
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
from audited_decision import AuditedGearDecider, observe_cross_checked_gear  # noqa: E402
from side_current import (  # noqa: E402
    SideCurrent, PREFIX_DIVERGENCE, default_side_path, is_divergence_known,
)
from reconcile_cursor import ResumableReconciler, _self_hash  # noqa: E402


def rewrite_in_place(path: Path, pos: int, old: bytes, new: bytes):
    ino_before = path.stat().st_ino
    size_before = path.stat().st_size
    with open(path, "r+b") as fh:
        fh.seek(pos)
        cur = fh.read(len(old))
        assert cur == old, (cur, old)
        fh.seek(pos)
        fh.write(new)
    assert path.stat().st_ino == ino_before and path.stat().st_size == size_before


class SideCurrentTests(unittest.TestCase):
    def sc(self, d, a=None):
        return SideCurrent(
            d / "events.json", d / "audit-segments", d / "ck.json",
            d / "side_current.json", appender=a,
        )

    def test_each_step_checks_exactly_one_sealed_file(self):
        d, a = make_chain("s21_one")
        side = self.sc(d, a)
        seen = []
        for _ in range(5):
            r = side.step()
            self.assertIsNotNone(r.file_checked)
            self.assertEqual(r.sealed_count, 3)  # base + 2 segments
            seen.append(r.file_checked)
            self.assertTrue(r.matched, r.reason)
            # bytes read bound by that one file's sealed prefix
            ck = json.loads((d / "ck.json").read_text())
            off = int(ck["files"][r.file_checked]["offset"])
            self.assertEqual(r.bytes_read, off)
            self.assertLessEqual(r.bytes_read, off)
        # round-robin: first 3 unique then wrap
        self.assertEqual(seen[:3], ["base", "segment-000001.jsonl", "segment-000002.jsonl"])
        self.assertEqual(seen[3], "base")
        # third step (last sealed file) advances next to base -> wrapped
        r_wrap = side.step()  # checks segment-000002 again in this loop? seen already has 5
        # re-init cursor progress: after 5 steps, next is segment-000001 (base,s1,s2,base,s1 -> next s2)
        # explicit wrap check on a fresh side:
        side2 = self.sc(d, a)
        side2.step(); side2.step()
        r3 = side2.step()
        self.assertEqual(r3.file_checked, "segment-000002.jsonl")
        self.assertTrue(r3.wrapped)

    def test_live_path_not_full_prefix_while_side_checks_one(self):
        """Live append/decide stays off the full-prefix path; side-current is separate."""
        d, a = make_chain("s21_live")
        side = self.sc(d, a)
        dec = AuditedGearDecider(a, side_path=d / "side_current.json")

        self.assertEqual(a.prefix_check, "none")
        ck = json.loads((d / "ck.json").read_text())
        sealed_total = sum(int(m["offset"]) for m in ck["files"].values())
        self.assertGreater(sealed_total, 0)
        self.assertGreaterEqual(len(ck["files"]), 2)

        # Live decide must not invoke side-current.step, and must not run prefix_check.
        a.prefix_bytes_read = 0
        stepped = {"n": 0}
        real_step = side.step

        def wrapped_step():
            stepped["n"] += 1
            return real_step()

        side.step = wrapped_step  # type: ignore
        r = dec.decide_from_chain(action="observe", body_id="t")
        self.assertTrue(r.audit_recorded)
        self.assertEqual(stepped["n"], 0, "live decide must not drive side-current")
        self.assertEqual(a.prefix_bytes_read, 0, "prefix_check=none must not full-scan sealed prefixes")

        # Side step alone: exactly one sealed file, bytes == that file's offset (< total)
        s = real_step()
        self.assertTrue(s.matched, s.reason)
        self.assertIsNotNone(s.file_checked)
        off = int(ck["files"][s.file_checked]["offset"])
        self.assertEqual(s.bytes_read, off)
        self.assertLess(s.bytes_read, sealed_total)

    def test_middle_rewrite_detected_appends_divergence_then_deny(self):
        d, a = make_chain("s21_div")
        side = self.sc(d, a)
        # warm: check base (ok), then rewrite segment-000001 middle, then step onto it
        r0 = side.step()
        self.assertEqual(r0.file_checked, "base")
        self.assertTrue(r0.matched)

        seg = d / "audit-segments" / "segment-000001.jsonl"
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        self.assertGreaterEqual(pos, 0)
        before_chain = chain_bytes(d)
        rewrite_in_place(seg, pos, b'"actor": "runtime"', b'"actor": "runtimX"')

        r1 = side.step()
        self.assertEqual(r1.file_checked, "segment-000001.jsonl")
        self.assertFalse(r1.matched)
        self.assertTrue(r1.divergence_known)
        self.assertTrue(r1.divergence_event_appended)
        self.assertTrue(is_divergence_known(d / "side_current.json"))

        # PREFIX_DIVERGENCE on chain (append-only growth of some file)
        after = chain_bytes(d)
        # prefix of previously sealed files preserved except we rewrote segment-000001 in place
        self.assertNotEqual(after["segment-000001.jsonl"], before_chain["segment-000001.jsonl"])
        # find the divergence event
        from test_incremental_append import all_events
        types = [e.get("event_type") for e in all_events(d)]
        self.assertIn(PREFIX_DIVERGENCE, types)

        # subsequent decide denies; gear unknown
        dec = AuditedGearDecider(a, side_path=d / "side_current.json")
        decision = dec.decide_from_chain(action="observe", body_id="t")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")
        self.assertIsNone(decision.server_gear)

        g, origin = observe_cross_checked_gear(a)
        self.assertIsNone(g)
        self.assertEqual(origin, "prefix_divergence")

    def test_body_loop_not_fenced_after_divergence(self):
        d, a = make_chain("s21_body")
        side = self.sc(d, a)
        # force divergence via local state without needing rewrite (simulate append failure path)
        st = {
            "side_current_version": 1,
            "next_name": "base",
            "divergence_known": True,
            "divergence": {"reason": "simulated", "detected_at": 0, "append_error": "no_appender"},
            "steps_done": 0,
            "last_checked": None,
            "last_bytes_read": 0,
            "last_reason": "simulated",
        }
        from side_current import _self_hash, _save_json_atomic
        st["self_sha256"] = _self_hash(st)
        _save_json_atomic(d / "side_current.json", st)

        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text(json.dumps({"id": "a", "action": "explore"}) + "\n")
        loop = BodyLoop(
            stream, state, FileUpstream(spool), body_id="body-test",
            audit_decider=AuditedGearDecider(a, side_path=d / "side_current.json"),
            audit_results=True,
        )
        out = loop.tick()
        self.assertFalse(out["fenced"])
        self.assertIn(out["status"], ("denied", "continue"))
        self.assertFalse(loop.fenced)
        # another tick with empty upstream: continue, not fenced
        out2 = loop.tick()
        self.assertEqual(out2["status"], "continue")
        self.assertFalse(out2["fenced"])
        self.assertEqual(out2.get("server_gear_display"), "unknown")
        self.assertEqual(out2.get("server_gear_origin"), "prefix_divergence")

    def test_append_failure_keeps_local_divergence(self):
        d, a = make_chain("s21_failapp")
        # appender that always fails
        class Boom:
            def append(self, *a, **k):
                raise OSError("sim-append-fail")

        side = SideCurrent(
            d / "events.json", d / "audit-segments", d / "ck.json",
            d / "side_current.json", appender=Boom(),
        )
        seg = d / "audit-segments" / "segment-000001.jsonl"
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        # step base first
        self.assertTrue(side.step().matched)
        rewrite_in_place(seg, pos, b'"actor": "runtime"', b'"actor": "runtimX"')
        before = chain_bytes(d)
        r = side.step()
        self.assertFalse(r.matched)
        self.assertTrue(r.divergence_known)
        self.assertFalse(r.divergence_event_appended)
        self.assertEqual(chain_bytes(d), before)  # chain untouched on append failure
        doc = json.loads((d / "side_current.json").read_text())
        self.assertTrue(doc["divergence_known"])
        self.assertIn("append_error", doc["divergence"])

    def test_forged_pending_recovered_after_discard_on_divergence(self):
        d, a = make_chain("s21_forge")
        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text(json.dumps({"id": "a", "action": "explore"}) + "\n")
        # fail WORK_DONE once so pending_auth remains
        orig = a.append
        cnt = {"n": 0}

        def flaky(event, **kw):
            if event is not None and event.get("event_type") == "WORK_DONE":
                cnt["n"] += 1
                if cnt["n"] == 1:
                    raise OSError("sim")
            return orig(event, **kw)

        a.append = flaky
        loop = BodyLoop(
            stream, state, FileUpstream(spool), body_id="body-test",
            audit_decider=AuditedGearDecider(a), audit_results=True,
        )
        loop.tick()
        a.append = orig

        rec = ResumableReconciler(
            d / "events.json", d / "audit-segments", d / "ck.json", d / "reconcile.json",
            side_path=d / "side_current.json",
        )
        o1 = rec.run()
        self.assertEqual(len(o1.incomplete_work), 1)
        # forge pending away with recomputed self hash (known gap of slice 15)
        rc_path = d / "reconcile.json"
        rc = json.loads(rc_path.read_text())
        rc["pending_auth"] = []
        rc["self_sha256"] = _self_hash(rc)
        rc_path.write_text(json.dumps(rc))
        # without divergence, gap remains
        o_gap = rec.run()
        self.assertEqual(o_gap.incomplete_work, [])

        # mark side-current divergence -> discard cache, full rescan recovers pending
        from side_current import _self_hash as sh, _save_json_atomic
        st = {
            "side_current_version": 1,
            "next_name": "base",
            "divergence_known": True,
            "divergence": {"reason": "forced", "detected_at": 0},
            "steps_done": 1,
            "last_checked": "base",
            "last_bytes_read": 0,
            "last_reason": "forced",
        }
        st["self_sha256"] = sh(st)
        _save_json_atomic(d / "side_current.json", st)

        before = chain_bytes(d)
        ck_before = (d / "ck.json").read_bytes()
        o2 = rec.run()
        self.assertTrue(getattr(o2, "discarded_reconcile", False) or not rc_path.exists())
        self.assertEqual(len(o2.incomplete_work), 1)
        # reconcile must not rewrite the audit chain / audit checkpoint
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual((d / "ck.json").read_bytes(), ck_before)

    def test_reconcile_never_writes_audit_chain(self):
        d, a = make_chain("s21_ro")
        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text(json.dumps({"id": "a", "action": "observe"}) + "\n")
        loop = BodyLoop(
            stream, state, FileUpstream(spool), body_id="body-test",
            audit_decider=AuditedGearDecider(a), audit_results=True,
        )
        loop.tick()
        before = chain_bytes(d)
        ck_before = (d / "ck.json").read_bytes()
        rec = ResumableReconciler(
            d / "events.json", d / "audit-segments", d / "ck.json", d / "reconcile.json",
        )
        rec.run()
        rec.run()
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual((d / "ck.json").read_bytes(), ck_before)
        self.assertTrue((d / "reconcile.json").exists())
        # no reconcile hash event type in chain
        from test_incremental_append import all_events
        self.assertNotIn("RECONCILE_CHECKPOINT", [e.get("event_type") for e in all_events(d)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
