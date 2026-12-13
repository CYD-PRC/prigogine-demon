"""DSH slice 31-40 blockers and segment-integrity regression tests.

These tests are intentionally fail-closed: an unreadable or wrongly linked record is
not a decision and never licenses a second decision. Linux/POSIX is required by the
existing audit appender's fcntl lock.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.body_loop import BodyLoop
from prigogine.event_stream import EventStream
from prigogine.local_bodies import LocalBody, LocalColony
from streaming_chain import ChainVerifier
from tests.test_pulled_gets_outcome import _audit_count, _events, _pull_only, _results


class RecoveryIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, name, gear=4, audit_results=False):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        self.chain_dir, self.ap = make_chain(name)
        self.dec = AuditedGearDecider(self.ap)
        self.b.bind_audit(self.dec)
        self.b.loop.audit_results = audit_results
        _server_switch(self.chain_dir, self.ap, gear)
        return self.ap

    def _pull(self, wid, action="shell"):
        self.a.offer_work(wid, action=action)
        self.b.pull_peers()
        return _pull_only(self.b)

    def _followup(self, event_type, auth_id, item_id):
        from audited_decision import record_followup
        from tests.test_legacy_undecidable import _audit_events
        auth = [e for e in _audit_events(self.ap, "AUTH_DECISION") if e["event_id"] == auth_id][0]
        details = {
            "body_id": "body-b", "action": "shell", "auth_event_id": auth_id,
            "auth_hash": auth["hash"], "item_id": item_id,
        }
        result = record_followup(self.ap, event_type, details, body_id="body-b")
        self.assertTrue(result.recorded)
        return result.event_id

    def _replace_event_line(self, event_id, replacement):
        from streaming_chain import iter_segment_events, segment_paths
        for path in segment_paths(self.ap.seg_dir):
            lines = path.read_bytes().splitlines(keepends=True)
            for index, raw in enumerate(lines):
                try:
                    event = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    continue
                if event.get("event_id") == event_id:
                    good = path.read_bytes()
                    updated = list(lines)
                    updated[index] = replacement
                    path.write_bytes(b"".join(updated))
                    return path, good
        self.fail(f"audit event {event_id} not found")

    def test_cross_item_auth_cannot_confirm_own_done(self):
        ap = self._bind("r1_cross_item")
        self._pull("cross-item")
        other = self.dec.decide_from_chain(action="shell", body_id="body-other", item_id="OTHER-ITEM")
        self.assertTrue(other.allowed)
        self.b.stream.append("work.done", {
            "body_id": "body-b", "work_id": "cross-item", "item_id": "cross-item",
            "audit_event_id": other.audit_event_id,
        })
        facts = self.b.loop._recovery_facts("cross-item")
        rec = self.b.loop._recorded_decision("cross-item", facts, {"action": "shell"})
        self.assertEqual(rec["state"], "unknown")
        self.assertNotEqual(rec["state"], "done")

    def test_cross_body_auth_cannot_confirm_own_done(self):
        ap = self._bind("r1_cross_body")
        self._pull("cross-body")
        other = self.dec.decide_from_chain(action="shell", body_id="body-other", item_id="cross-body")
        self.assertTrue(other.allowed)
        self.b.stream.append("work.done", {
            "body_id": "body-b", "work_id": "cross-body", "item_id": "cross-body",
            "audit_event_id": other.audit_event_id,
        })
        facts = self.b.loop._recovery_facts("cross-body")
        rec = self.b.loop._recorded_decision("cross-body", facts, {"action": "shell"})
        self.assertEqual(rec["state"], "unknown")

    def test_done_must_link_to_same_decision(self):
        ap = self._bind("r1_done_link", audit_results=True)
        self._pull("wrong-link")
        wrong = self.dec.decide_from_chain(action="shell", body_id="body-b")
        own = self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="wrong-link")
        self.assertTrue(own.allowed)
        self._followup("WORK_DONE", wrong.audit_event_id, "wrong-link")
        self._followup("POLL_OK", wrong.audit_event_id, "wrong-link")
        facts = self.b.loop._recovery_facts("wrong-link")
        rec = self.b.loop._recorded_decision("wrong-link", facts, {"action": "shell"})
        self.assertEqual(rec["state"], "unrecorded")

    def test_valid_done_link_still_returns_done(self):
        ap = self._bind("r1_valid_link", audit_results=True)
        self._pull("valid-link")
        own = self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="valid-link")
        self._followup("WORK_DONE", own.audit_event_id, "valid-link")
        self._followup("POLL_OK", own.audit_event_id, "valid-link")
        facts = self.b.loop._recovery_facts("valid-link")
        rec = self.b.loop._recorded_decision("valid-link", facts, {"action": "shell"})
        self.assertEqual(rec["state"], "done")
        self.assertEqual(rec["decision_event_id"], own.audit_event_id)

    def test_done_from_other_body_is_not_completion(self):
        ap = self._bind("r1_done_body")
        self._pull("done-body")
        own = self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="done-body")
        self.b.stream.append("work.done", {
            "body_id": "body-other", "work_id": "done-body", "item_id": "done-body",
            "audit_event_id": own.audit_event_id,
        })
        facts = self.b.loop._recovery_facts("done-body")
        rec = self.b.loop._recorded_decision("done-body", facts, {"action": "shell"})
        self.assertEqual(rec["state"], "unrecorded")

    def test_own_and_blocking_stays_unconfirmable(self):
        ap = self._bind("r1_own_blocking", audit_results=True)
        self._pull("own-block")
        own = self.dec.decide_from_chain(action="shell", body_id="body-b")
        self._followup("WORK_DONE", own.audit_event_id, "own-block")
        blocking = self.dec.decide_from_chain(action="shell", body_id="body-b")
        facts = self.b.loop._recovery_facts("own-block")
        rec = self.b.loop._recorded_decision("own-block", facts, {"action": "shell"})
        self.assertEqual(rec["state"], "unknown")
        self.assertTrue(rec["unconfirmable"])
        self.assertEqual(rec["legacy_event_id"], blocking.audit_event_id)

    def _assert_segment_corruption_skips_then_recovers(self, wid, torn):
        ap = self._bind("r1_segment_" + wid, gear=2)
        item = self._pull(wid)
        decided = self.b.loop._decide(item, 0)
        self.assertEqual(decided["status"], "denied")
        aid = decided["event_id"]
        auth_n = _audit_count(ap, "AUTH_DECISION")
        if torn:
            path, good = self._replace_event_line(aid, b'{"event_id": "torn"}')
        else:
            path, good = self._replace_event_line(aid, b'{"broken":\n')
        before = path.read_bytes()
        for _ in range(2):
            rb = self.b.tick()
            self.assertEqual(rb["recovery"]["status"], "skipped")
            self.assertTrue(str(rb["recovery"]["reason"]).startswith("audit_lookup_failed"))
            self.assertFalse(rb["fenced"])
        self.assertEqual(_results(self.b, wid), [])
        self.assertEqual(path.read_bytes(), before)
        path.write_bytes(good)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual([e.payload["outcome"] for e in _results(self.b, wid)], ["denied"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_bad_segment_json_skips_then_recovers(self):
        self._assert_segment_corruption_skips_then_recovers("bad-json", False)

    def test_torn_segment_tail_skips_then_recovers(self):
        self._assert_segment_corruption_skips_then_recovers("torn-tail", True)

    def test_chain_verifier_fails_on_bad_segment(self):
        ap = self._bind("r1_verifier_bad")
        aid = self.dec.decide_from_chain(action="shell", body_id="body-b").audit_event_id
        path, good = self._replace_event_line(aid, b'not-json\n')
        result = ChainVerifier(ap.base, ap.seg_dir, ap.ckpt).verify()
        self.assertFalse(result.ok)
        self.assertEqual(result.error["kind"], "segment_invalid_json")
        path.write_bytes(good)

    def test_bad_own_stream_line_skips_without_decision(self):
        self._pull("own-bad")
        segment = self.b.root / "stream/segments/segment-000001.jsonl"
        good = segment.read_bytes()
        segment.write_bytes(good + b'{"bad":\n')
        before = segment.read_bytes()
        rb = self.b.loop.tick()
        self.assertEqual(rb["status"], "continue")
        self.assertEqual(rb["reason"], "own_stream_unreadable")
        self.assertEqual(segment.read_bytes(), before)
        segment.write_bytes(good)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(_results(self.b, "own-bad")), 1)
        self.assertEqual(len(_events(self.b.stream, "auth.decision")), 1)

    def test_bad_peer_line_is_not_absence_or_intake(self):
        self.a.offer_work("peer-bad")
        segment = self.a.root / "stream/segments/segment-000001.jsonl"
        good = segment.read_bytes()
        segment.write_bytes(b'{"broken":\n' + good)
        results = self.b.pull_peers()
        self.assertEqual(results[0]["reason"], "peer_stream_unreadable")
        self.assertFalse(results[0]["fenced"])
        self.assertEqual(_events(self.b.stream, "work.intake"), [])
        segment.write_bytes(good)
        results = self.b.pull_peers()
        self.assertIn("peer-bad", results[0]["intaken"])
        self.assertEqual(len(_events(self.b.stream, "work.intake")), 1)

    def test_concurrent_ticks_share_commit_lock(self):
        self.a.offer_work("concurrent")
        self.b.pull_peers()
        fresh = LocalBody(root=self.b.root, body_id="body-b", peers=[])
        real_append = EventStream.append
        gate = threading.Lock()
        attempts = []
        first = threading.Event()
        release = threading.Event()

        def gated(stream, kind, payload=None):
            if kind == "work.pulled" and stream.root == self.b.stream.root:
                with gate:
                    attempts.append(kind)
                    if len(attempts) == 1:
                        first.set()
                if not release.wait(2):
                    raise TimeoutError("test gate timed out")
            return real_append(stream, kind, payload)

        results = []
        with mock.patch.object(EventStream, "append", gated):
            one = threading.Thread(target=lambda: results.append(self.b.loop.tick()))
            two = threading.Thread(target=lambda: results.append(fresh.loop.tick()))
            one.start()
            self.assertTrue(first.wait(2))
            two.start()
            time.sleep(0.3)
            release.set()
            one.join(3)
            two.join(3)
        self.assertFalse(one.is_alive() or two.is_alive())
        self.assertEqual(len(results), 2)
        self.assertEqual(attempts, ["work.pulled"])
        self.assertEqual(len(_events(self.b.stream, "work.pulled")), 1)
        self.assertEqual(len(_events(self.b.stream, "auth.decision")), 1)
        self.assertEqual(len(_results(self.b, "concurrent")), 1)


if __name__ == "__main__":
    unittest.main()
