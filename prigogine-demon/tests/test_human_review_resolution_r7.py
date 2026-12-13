"""R7: explicit one-shot human close/reoffer for review-required work."""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prigogine.event_stream import EventStream
from prigogine.local_bodies import LocalBody, LocalColony

REVIEW = "work.review.required"
RESOLVED = "work.review.resolved"


def _events(body, kind):
    return [e for e, _, _ in body.stream.iter_events() if e.kind == kind]


def _results(body, wid):
    return [e for e in _events(body, "work.result") if e.payload.get("work_id") == wid]


class HumanReviewResolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _review(self, wid, outcome):
        self.a.offer_work(wid)
        self.b.stream.append("work.result", {
            "work_id": wid, "outcome": outcome, "from_peer": "body-a",
            "body_id": "body-b", "result_is_authorization": False,
        })
        self.a.pull_peers()
        reviews = [e for e in _events(self.a, REVIEW) if e.payload.get("work_id") == wid]
        self.assertEqual(len(reviews), 1)
        return reviews[0]

    def test_close_is_one_shot_and_never_reoffers(self):
        review = self._review("close-me", "unconfirmable")
        result = self.a.human_resolve_review(review.event_id, "close")
        self.assertEqual(result["status"], "closed")
        self.assertEqual(len(_events(self.a, RESOLVED)), 1)
        self.assertEqual(len(_events(self.a, "work.offer")), 1)
        for _ in range(3):
            fresh = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))
            again = fresh.human_resolve_review(review.event_id, "close")
            self.assertEqual(again["status"], "already_resolved")
        self.assertEqual(len(_events(self.a, RESOLVED)), 1)
        self.assertEqual(len(_events(self.a, "work.offer")), 1)

    def test_reoffer_uses_new_id_and_does_not_authorize_receiver(self):
        review = self._review("retry-me", "item_unknown")
        result = self.a.human_resolve_review(review.event_id, "reoffer", action="shell", claimed_gear=4)
        self.assertEqual(result["status"], "reoffered")
        new_id = result["new_work_id"]
        self.assertNotEqual(new_id, "retry-me")
        offers = [e for e in _events(self.a, "work.offer") if e.payload.get("work_id") == new_id]
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].payload["retry_of"], "retry-me")
        self.assertIs(offers[0].payload["human_initiated"], True)
        self.assertIs(offers[0].payload["result_is_authorization"], False)
        again = self.a.human_resolve_review(review.event_id, "reoffer", action="shell")
        self.assertEqual(again["status"], "already_resolved")
        self.assertEqual(len(offers), 1)
        denied = None
        for _ in range(4):
            denied = self.b.tick()
            if _results(self.b, new_id):
                break
        self.assertEqual(denied["status"], "denied")
        self.assertIsNone(denied["server_gear"])
        self.assertEqual(len(_results(self.b, new_id)), 1)
        self.assertEqual(_results(self.b, new_id)[0].payload["outcome"], "denied")

    def test_offer_failure_leaves_resolution_unwritten_and_retries(self):
        review = self._review("offer-fail", "unconfirmable")
        real = EventStream.append
        failed = []

        def flaky(stream, kind, payload=None):
            if (stream.root == self.a.stream.root and kind == "work.offer"
                    and (payload or {}).get("review_event_id") == review.event_id and not failed):
                failed.append(True)
                raise OSError("injected reoffer failure")
            return real(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            result = self.a.human_resolve_review(review.event_id, "reoffer", action="shell")
        self.assertEqual(result["status"], "error")
        self.assertEqual(_events(self.a, RESOLVED), [])
        self.assertEqual(len(_events(self.a, "work.offer")), 1)
        result = self.a.human_resolve_review(review.event_id, "reoffer", action="shell")
        self.assertEqual(result["status"], "reoffered")
        self.assertEqual(len(_events(self.a, "work.offer")), 2)
        self.assertEqual(len(_events(self.a, RESOLVED)), 1)

    def test_resolution_failure_after_offer_does_not_duplicate_offer(self):
        review = self._review("resolution-fail", "item_unknown")
        real = EventStream.append
        failed = []

        def flaky(stream, kind, payload=None):
            if stream.root == self.a.stream.root and kind == RESOLVED and not failed:
                failed.append(True)
                raise OSError("injected resolution failure")
            return real(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            result = self.a.human_resolve_review(review.event_id, "reoffer", action="shell")
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(_events(self.a, "work.offer")), 2)
        self.assertEqual(_events(self.a, RESOLVED), [])
        result = self.a.human_resolve_review(review.event_id, "reoffer", action="shell")
        self.assertEqual(result["status"], "reoffered")
        self.assertEqual(len(_events(self.a, "work.offer")), 2)
        self.assertEqual(len(_events(self.a, RESOLVED)), 1)

    def test_invalid_requests_create_nothing(self):
        review = self._review("invalid", "item_unknown")
        missing_action = self.a.human_resolve_review(review.event_id, "reoffer")
        self.assertEqual(missing_action["status"], "invalid_request")
        self.assertEqual(self.a.human_resolve_review("missing", "close")["status"], "not_found")
        self.assertEqual(len(_events(self.a, "work.offer")), 1)
        self.assertEqual(_events(self.a, RESOLVED), [])

    def test_resolved_record_is_not_offer_or_echo(self):
        self.b.stream.append(RESOLVED, {
            "kind": "work.offer", "work_id": "fake-resolved-offer",
            "review_event_id": "fake", "status": "reoffered",
        })
        self.a.pull_peers()
        self.assertEqual(_events(self.a, "work.intake"), [])
        echoes = [e for e in _events(self.a, "peer.observed")
                  if e.payload.get("peer_kind") == RESOLVED]
        self.assertEqual(echoes, [])

    def _concurrent_resolve(self, review, first, second):
        other = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))
        self.assertIs(other.loop._tick_lock, self.a.loop._tick_lock)
        barrier = threading.Barrier(2)
        results = []
        real = EventStream.append

        def slowed(stream, kind, payload=None):
            if stream.root == self.a.stream.root and kind == RESOLVED:
                time.sleep(0.1)  # without the shared lock both scans finish first
            return real(stream, kind, payload)

        def invoke(body, resolution):
            barrier.wait()
            results.append(body.human_resolve_review(
                review.event_id, resolution, action="shell",
            ))

        with mock.patch.object(EventStream, "append", slowed):
            one = threading.Thread(target=invoke, args=(self.a, first))
            two = threading.Thread(target=invoke, args=(other, second))
            one.start()
            two.start()
            one.join(3)
            two.join(3)
        self.assertFalse(one.is_alive() or two.is_alive())
        self.assertEqual(len(results), 2)
        return results

    def test_concurrent_close_close_has_one_resolution(self):
        review = self._review("concurrent-close", "unconfirmable")
        results = self._concurrent_resolve(review, "close", "close")
        self.assertEqual(sorted(r["status"] for r in results), ["already_resolved", "closed"])
        self.assertEqual(len(_events(self.a, RESOLVED)), 1)
        self.assertEqual(len(_events(self.a, "work.offer")), 1)

    def test_concurrent_close_reoffer_has_one_winner(self):
        review = self._review("concurrent-mixed", "item_unknown")
        results = self._concurrent_resolve(review, "close", "reoffer")
        statuses = sorted(r["status"] for r in results)
        self.assertIn("already_resolved", statuses)
        resolved = _events(self.a, RESOLVED)
        self.assertEqual(len(resolved), 1)
        winner = next(r for r in results if r["status"] != "already_resolved")
        self.assertEqual(winner["status"], resolved[0].payload["status"])
        expected_offers = 2 if resolved[0].payload["status"] == "reoffered" else 1
        self.assertEqual(len(_events(self.a, "work.offer")), expected_offers)

    def test_concurrent_reoffer_reoffer_has_one_new_offer(self):
        review = self._review("concurrent-reoffer", "unconfirmable")
        results = self._concurrent_resolve(review, "reoffer", "reoffer")
        self.assertEqual(sorted(r["status"] for r in results), ["already_resolved", "reoffered"])
        self.assertEqual(len(_events(self.a, RESOLVED)), 1)
        self.assertEqual(len(_events(self.a, "work.offer")), 2)


if __name__ == "__main__":
    unittest.main()
