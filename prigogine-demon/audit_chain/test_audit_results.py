"""Slice 13: WORK_DONE / POLL_OK recorded in the segmented audit chain."""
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
from test_incremental_append import make_chain, all_events  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
from streaming_chain import ChainVerifier  # noqa: E402


def audit_types(d):
    return [e.get("event_type") for e in all_events(d)]


class AuditResultsTests(unittest.TestCase):
    def setup_loop(self, name, items, audit_results=True):
        d, a = make_chain(name)
        body = d / "body"
        body.mkdir(exist_ok=True)
        stream = EventStream(body / "stream")
        state = DerivedState(body / "checkpoint.json")
        spool = body / "spool.jsonl"
        spool.write_text("".join(json.dumps(i) + "\n" for i in items))
        loop = BodyLoop(stream, state, FileUpstream(spool), body_id="body-test",
                        audit_decider=AuditedGearDecider(a), audit_results=audit_results)
        return d, a, stream, loop

    def test_auth_work_poll_all_recorded_and_linked(self):
        d, a, stream, loop = self.setup_loop("s13_ok", [{"id": "t1", "action": "explore"}])
        r = loop.tick()
        self.assertEqual(r["status"], "ok")
        self.assertTrue(r["work_recorded"] and r["poll_recorded"])
        evs = all_events(d)
        self.assertEqual([e["event_type"] for e in evs[-3:]], ["AUTH_DECISION", "WORK_DONE", "POLL_OK"])
        auth, work, poll = evs[-3:]
        self.assertEqual(work["prev_hash"], auth["hash"])
        self.assertEqual(poll["prev_hash"], work["hash"])
        self.assertEqual(work["details"]["auth_event_id"], auth["event_id"])
        self.assertEqual(work["details"]["auth_hash"], auth["hash"])
        self.assertEqual(poll["details"]["work_event_id"], work["event_id"])
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint and v.events_verified_this_run == 0)

    def test_work_done_append_failure_not_reported_ok(self):
        d, a, stream, loop = self.setup_loop("s13_workfail", [{"id": "t2", "action": "explore"}])
        orig = a.append
        calls = {"n": 0}

        def flaky(event, **kw):
            calls["n"] += 1
            if calls["n"] == 2:  # AUTH ok, WORK_DONE fails
                raise OSError("simulated result append failure")
            return orig(event, **kw)
        a.append = flaky
        r = loop.tick()
        a.append = orig
        self.assertEqual(r["status"], "result_unrecorded")
        self.assertEqual(r["reason"], "authorized_result_not_recorded")
        self.assertTrue(r["audit_recorded"])
        self.assertFalse(r["work_recorded"])
        self.assertFalse(r["fenced"])
        self.assertEqual(audit_types(d)[-1], "AUTH_DECISION")
        self.assertTrue(all_events(d)[-1]["details"]["policy_allowed"])
        # loop continues
        r2 = loop.tick()
        self.assertEqual((r2["status"], r2["reason"], r2["fenced"]), ("continue", "upstream_absent", False))

    def test_poll_ok_append_failure_not_reported_ok(self):
        d, a, stream, loop = self.setup_loop("s13_pollfail", [{"id": "t3", "action": "explore"}])
        orig = a.append
        calls = {"n": 0}

        def flaky(event, **kw):
            calls["n"] += 1
            if calls["n"] == 3:
                raise OSError("simulated poll append failure")
            return orig(event, **kw)
        a.append = flaky
        r = loop.tick()
        a.append = orig
        self.assertEqual(r["status"], "result_unrecorded")
        self.assertEqual(r["reason"], "work_done_recorded_poll_ok_missing")
        self.assertTrue(r["work_recorded"])
        self.assertFalse(r["poll_recorded"])
        self.assertEqual([e for e in audit_types(d)][-2:], ["AUTH_DECISION", "WORK_DONE"])

    def test_result_failure_by_unverifiable_tail(self):
        d, a, stream, loop = self.setup_loop("s13_tail", [{"id": "t4", "action": "explore"}])
        orig = a.append
        calls = {"n": 0}

        def tamper_then_append(event, **kw):
            calls["n"] += 1
            if calls["n"] == 2:
                last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
                data = last.read_bytes()
                pos = data.rfind(b'"actor": "body-test"')
                with open(last, "r+b") as fh:
                    fh.seek(pos)
                    fh.write(b'"actor": "body-tesX"')
            return orig(event, **kw)
        a.append = tamper_then_append
        r = loop.tick()
        a.append = orig
        self.assertEqual(r["status"], "result_unrecorded")
        self.assertIn("ChainAnchorError", r["result_error"])

    def test_denied_decision_writes_no_result(self):
        d, a, stream, loop = self.setup_loop("s13_denied", [{"id": "t5", "action": "shell", "claimed_gear": 4}])
        r = loop.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(audit_types(d)[-1], "AUTH_DECISION")
        self.assertNotIn("WORK_DONE", audit_types(d))

    def test_upstream_absent_not_fenced(self):
        d, a, stream, loop = self.setup_loop("s13_absent", [])
        for r in loop.run(ticks=2):
            self.assertEqual((r["status"], r["reason"], r["fenced"]), ("continue", "upstream_absent", False))
        self.assertNotIn("WORK_DONE", audit_types(d))

    def test_without_flag_slice9_behaviour(self):
        d, a, stream, loop = self.setup_loop("s13_flagoff", [{"id": "t6", "action": "explore"}], audit_results=False)
        r = loop.tick()
        self.assertEqual(r["status"], "ok")
        self.assertNotIn("WORK_DONE", audit_types(d))
        kinds = [e.kind for e, _, _ in stream.iter_events()]
        self.assertIn("work.done", kinds)


if __name__ == "__main__":
    unittest.main(verbosity=2)
