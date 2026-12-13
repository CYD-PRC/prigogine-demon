"""R6: active own-stream backfill of missing review-required records."""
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


class SenderReviewBackfillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _old_seen(self, wid, outcome, result_event_id=None, peer="body-b"):
        return self.a.stream.append("work.result.seen", {
            "body_id": "body-a", "work_id": wid, "outcome": outcome,
            "result_peer_id": peer, "result_event_id": result_event_id or f"old-{wid}",
            "result_is_authorization": False, "recovered": True,
        })

    def test_old_seen_backfills_after_cursor_already_passed(self):
        self._old_seen("old-u", "unconfirmable")
        fresh = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))
        fresh.pull_peers()  # no peer result exists; only own seen can drive this
        reviews = _events(self.a, REVIEW)
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0].payload["work_id"], "old-u")
        self.assertEqual(reviews[0].payload["outcome"], "unconfirmable")
        self.assertIs(reviews[0].payload["automatic_reoffer"], False)
        for _ in range(3):
            fresh = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))
            fresh.pull_peers()
        self.assertEqual(len(_events(self.a, REVIEW)), 1)
        self.assertEqual(len(_events(self.a, "work.result.seen")), 1)
        self.assertEqual(_events(self.a, "work.offer"), [])

    def test_item_unknown_old_seen_backfills(self):
        self._old_seen("old-i", "item_unknown")
        self.a.pull_peers()
        reviews = _events(self.a, REVIEW)
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0].payload["outcome"], "item_unknown")

    def test_other_seen_outcomes_do_not_backfill(self):
        for index, outcome in enumerate(("done", "denied", "unrecorded")):
            self._old_seen(f"plain-{index}", outcome)
        self.a.pull_peers()
        self.assertEqual(_events(self.a, REVIEW), [])

    def test_backfill_failure_retries_without_new_seen(self):
        self._old_seen("old-fail", "unconfirmable")
        real = EventStream.append
        failed = []

        def flaky(stream, kind, payload=None):
            if stream.root == self.a.stream.root and kind == REVIEW and not failed:
                failed.append(True)
                raise OSError("injected backfill failure")
            return real(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            self.a.pull_peers()
        self.assertEqual(_events(self.a, REVIEW), [])
        self.a.pull_peers()
        self.assertEqual(len(_events(self.a, REVIEW)), 1)
        self.assertEqual(len(_events(self.a, "work.result.seen")), 1)

    def test_backfill_then_peer_reread_does_not_duplicate(self):
        result = self.b.stream.append("work.result", {
            "work_id": "old-reread", "outcome": "item_unknown",
            "from_peer": "body-a", "body_id": "body-b",
            "result_is_authorization": False,
        })
        self._old_seen("old-reread", "item_unknown", result.event_id)
        self.a.pull_peers()
        self.a.discard_peer_cursors()
        self.a.pull_peers()
        self.assertEqual(len(_events(self.a, REVIEW)), 1)
        self.assertEqual(len(_events(self.a, "work.result.seen")), 1)


if __name__ == "__main__":
    unittest.main()
