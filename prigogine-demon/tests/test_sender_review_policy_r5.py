"""R5: sender-side human review for unconfirmable/item_unknown results."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prigogine.event_stream import EventStream
from prigogine.local_bodies import LocalBody, LocalColony

REVIEW = "work.review.required"


def _events(body, kind):
    return [e for e, _, _ in body.stream.iter_events() if e.kind == kind]


def _seen(body, wid=None):
    return [e for e in _events(body, "work.result.seen")
            if wid is None or e.payload.get("work_id") == wid]


def _reviews(body, wid=None):
    return [e for e in _events(body, REVIEW)
            if wid is None or e.payload.get("work_id") == wid]


class SenderReviewPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")
        self.c = self.colony.body("body-c")

    def tearDown(self):
        self.tmp.cleanup()

    def _result(self, body, wid, outcome, **extra):
        payload = {
            "work_id": wid, "outcome": outcome, "from_peer": "body-a",
            "body_id": body.body_id, "result_is_authorization": False,
            "recovered": True,
        }
        payload.update(extra)
        return body.stream.append("work.result", payload)

    def test_unconfirmable_requires_manual_review_no_reoffer_or_authorization(self):
        self.a.offer_work("review-u")
        result = self._result(self.b, "review-u", "unconfirmable")
        self.a.pull_peers()
        seen = _seen(self.a, "review-u")
        reviews = _reviews(self.a, "review-u")
        self.assertEqual(len(seen), 1)
        self.assertEqual(len(reviews), 1)
        payload = reviews[0].payload
        self.assertEqual(payload["status"], "pending_human_review")
        self.assertEqual(payload["outcome"], "unconfirmable")
        self.assertEqual(payload["result_event_id"], result.event_id)
        self.assertIs(payload["automatic_reoffer"], False)
        self.assertIs(payload["result_is_authorization"], False)
        for _ in range(4):
            self.a.discard_peer_cursors()
            fresh = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))
            fresh.pull_peers()
        self.assertEqual(len(_events(self.a, "work.offer")), 1)
        self.assertEqual(len(_reviews(self.a, "review-u")), 1)
        self.a.enqueue({"id": "local-after-review", "action": "shell"})
        denied = self.a.loop.tick()
        self.assertEqual(denied["status"], "denied")
        self.assertIsNone(denied["server_gear"])

    def test_item_unknown_requires_manual_review(self):
        self.a.offer_work("review-i")
        self._result(self.b, "review-i", "item_unknown")
        self.a.pull_peers()
        review = _reviews(self.a, "review-i")
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0].payload["outcome"], "item_unknown")
        self.assertIs(review[0].payload["automatic_reoffer"], False)

    def test_other_outcomes_do_not_create_review(self):
        for index, outcome in enumerate(("done", "denied", "unrecorded")):
            wid = f"plain-{index}"
            self.a.offer_work(wid)
            self._result(self.b, wid, outcome)
        self.a.pull_peers()
        self.assertEqual(_reviews(self.a), [])
        self.assertEqual(len(_seen(self.a)), 3)

    def test_review_append_failure_delays_seen_and_retries(self):
        self.a.offer_work("review-fail")
        self._result(self.b, "review-fail", "unconfirmable")
        real = EventStream.append
        failed = []

        def flaky(stream, kind, payload=None):
            if stream.root == self.a.stream.root and kind == REVIEW and not failed:
                failed.append(True)
                raise OSError("injected review append failure")
            return real(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            result = self.a.pull_peers()[0]
        self.assertTrue(result["result_seen_error"])
        self.assertEqual(_seen(self.a, "review-fail"), [])
        self.assertEqual(_reviews(self.a, "review-fail"), [])
        self.a.pull_peers()
        self.assertEqual(len(_seen(self.a, "review-fail")), 1)
        self.assertEqual(len(_reviews(self.a, "review-fail")), 1)

    def test_seen_failure_after_review_does_not_duplicate_review(self):
        self.a.offer_work("seen-fail")
        self._result(self.b, "seen-fail", "item_unknown")
        real = EventStream.append
        failed = []

        def flaky(stream, kind, payload=None):
            if stream.root == self.a.stream.root and kind == "work.result.seen" and not failed:
                failed.append(True)
                raise OSError("injected seen append failure")
            return real(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            result = self.a.pull_peers()[0]
        self.assertTrue(result["result_seen_error"])
        self.assertEqual(len(_reviews(self.a, "seen-fail")), 1)
        self.assertEqual(_seen(self.a, "seen-fail"), [])
        self.a.pull_peers()
        self.assertEqual(len(_reviews(self.a, "seen-fail")), 1)
        self.assertEqual(len(_seen(self.a, "seen-fail")), 1)

    def test_multiple_receivers_have_distinct_review_records(self):
        self.a.offer_work("broadcast")
        self._result(self.b, "broadcast", "unconfirmable")
        self._result(self.c, "broadcast", "item_unknown")
        self.a.pull_peers()
        self.assertEqual(len(_seen(self.a, "broadcast")), 2)
        reviews = _reviews(self.a, "broadcast")
        self.assertEqual(len(reviews), 2)
        self.assertEqual({e.payload["result_peer_id"] for e in reviews}, {"body-b", "body-c"})
        self.assertEqual(len(_events(self.a, "work.offer")), 1)

    def test_review_record_is_never_offer_or_observation_echo(self):
        self.b.stream.append(REVIEW, {
            "kind": "work.offer", "work_id": "malicious-review",
            "from_peer": "body-a", "automatic_reoffer": False,
        })
        self.a.pull_peers()
        self.assertEqual(_events(self.a, "work.intake"), [])
        echoes = [e for e in _events(self.a, "peer.observed")
                  if e.payload.get("peer_kind") == REVIEW]
        self.assertEqual(echoes, [])


if __name__ == "__main__":
    unittest.main()
