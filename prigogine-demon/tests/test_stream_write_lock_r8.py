"""R8: shared stream writer lock, lock order and discardable review index."""
from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prigogine.event_stream import EventStream
from prigogine.local_bodies import LocalBody, LocalColony


def _events(body, kind=None):
    return [e for e, _, _ in body.stream.iter_events() if kind is None or e.kind == kind]


class StreamWriteLockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.colony = LocalColony.create(Path(self.tmp.name) / "colony")
        self.a = self.colony.body("body-a")
        self.other = LocalBody(root=self.a.root, body_id="body-a", peers=list(self.a.peers))

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_lock_is_shared_and_negative_control(self):
        self.assertIs(self.a.stream._lock, self.other.stream._lock)
        separate = LocalBody(root=Path(self.tmp.name) / "separate", body_id="body-separate")
        self.assertIsNot(self.a.stream._lock, separate.stream._lock)
        # Negative control: per-instance locks would make the shared assertion fail.
        self.other.stream._lock = threading.RLock()
        self.assertIsNot(self.a.stream._lock, self.other.stream._lock)

    def test_tick_then_write_lock_order(self):
        calls = []

        class Recorder:
            def __init__(self, name):
                self.name = name
                self.lock = threading.RLock()

            def __enter__(self):
                calls.append(self.name)
                self.lock.acquire()
                return self

            def __exit__(self, *args):
                self.lock.release()

        self.a.loop._tick_lock = Recorder("tick")
        self.a.stream._lock = Recorder("write")
        self.a.offer_work("lock-order")
        self.assertEqual(calls, ["tick", "write"])

    def test_offer_and_pull_peers_concurrent_complete_once(self):
        barrier = threading.Barrier(2)
        errors = []

        def offer():
            try:
                barrier.wait()
                for index in range(8):
                    self.a.offer_work(f"write-race-{index}")
            except Exception as exc:
                errors.append(exc)

        def pull():
            try:
                barrier.wait()
                for _ in range(8):
                    self.other.pull_peers()
            except Exception as exc:
                errors.append(exc)

        one = threading.Thread(target=offer)
        two = threading.Thread(target=pull)
        one.start(); two.start()
        one.join(5); two.join(5)
        self.assertFalse(one.is_alive() or two.is_alive())
        self.assertEqual(errors, [])
        events = _events(self.a)
        self.assertEqual(len({event.event_id for event in events}), len(events))
        self.assertEqual(len(_events(self.a, "work.offer")), 8)
        receiver = self.colony.body("body-b")
        for _ in range(8):
            receiver.tick()
        self.assertEqual(len(_events(receiver, "work.intake")), 8)
        self.assertEqual(len(_events(receiver, "work.result")), 8)

    def test_offer_and_tick_concurrent_no_duplicate_decisions(self):
        barrier = threading.Barrier(2)
        errors = []

        def offer():
            try:
                barrier.wait()
                for index in range(6):
                    self.a.offer_work(f"tick-race-{index}")
            except Exception as exc:
                errors.append(exc)

        def tick():
            try:
                barrier.wait()
                for _ in range(6):
                    self.other.tick()
            except Exception as exc:
                errors.append(exc)

        one = threading.Thread(target=offer)
        two = threading.Thread(target=tick)
        one.start(); two.start()
        one.join(5); two.join(5)
        self.assertFalse(one.is_alive() or two.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(_events(self.a, "work.offer")), 6)
        receiver = self.colony.body("body-b")
        for _ in range(6):
            receiver.tick()
        self.assertEqual(len(_events(receiver, "work.result")), 6)
        self.assertEqual(len(_events(receiver, "work.pulled")), 6)

    def test_review_index_drop_corruption_and_append_rebuild(self):
        self.a.offer_work("index-check")
        # Put the result on the receiver stream where pull_peers can see it.
        receiver = self.colony.body("body-b")
        receiver.stream.append("work.result", {
            "work_id": "index-check", "outcome": "unconfirmable",
            "from_peer": "body-a", "body_id": "body-b",
            "result_is_authorization": False,
        })
        self.a.pull_peers()
        review = _events(self.a, "work.review.required")[0]
        self.assertEqual(self.a.human_resolve_review(review.event_id, "close")["status"], "closed")
        self.a._review_index = None
        self.assertEqual(self.a.human_resolve_review(review.event_id, "close")["status"], "already_resolved")
        self.a._review_index = (("corrupt",), {})
        self.assertEqual(self.a.human_resolve_review(review.event_id, "close")["status"], "already_resolved")
        self.a.offer_work("index-signature-change")
        self.assertEqual(self.a.human_resolve_review(review.event_id, "close")["status"], "already_resolved")
        self.assertEqual(len(_events(self.a, "work.review.resolved")), 1)
        # The valid cache now avoids a full event scan altogether.
        with mock.patch.object(EventStream, "iter_events", side_effect=AssertionError("full scan used")):
            self.assertEqual(self.a.human_resolve_review(review.event_id, "close")["status"], "already_resolved")


if __name__ == "__main__":
    unittest.main()
