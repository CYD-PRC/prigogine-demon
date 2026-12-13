"""Slice 34: peer_work_intake decided at most once (peek, work.pulled, then drop).

The local spool is a discardable queue. Irreversible memory is this body's own stream.
Crash between removing the spool line and appending work.pulled must not cause a second
decision. work.pulled already present with the line still in the spool must not decide
again; the line is dropped. No central ledger, no fence.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prigogine.event_stream import EventStream  # noqa: E402
from prigogine.local_bodies import (  # noqa: E402
    LocalColony,
    WORK_INTAKE_KIND,
    WORK_PULLED_KIND,
    WORK_RESULT_KIND,
    WORK_RESULT_SEEN_KIND,
)


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _results(body, wid=None):
    out = _events(body.stream, WORK_RESULT_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    return out


def _pulled(body, wid=None):
    out = _events(body.stream, WORK_PULLED_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    return out


def _seen(body, wid=None, result_peer=None):
    out = _events(body.stream, WORK_RESULT_SEEN_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    if result_peer is not None:
        out = [e for e in out if e.payload.get("result_peer_id") == result_peer]
    return out


def _spool_items(body):
    if not body.spool_path.exists():
        return []
    out = []
    with open(body.spool_path, "rb") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            try:
                out.append(json.loads(raw.decode("utf-8")))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
    return out


def _auth_decisions(body):
    return _events(body.stream, "auth.decision")


class DecideOnceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")
        self.c = self.colony.body("body-c")

    def tearDown(self):
        self.tmp.cleanup()

    def _intake_once(self, wid="w-crash"):
        self.a.offer_work(wid, action="shell")
        peers = self.b.pull_peers()
        self.assertTrue(any(wid in (p.get("intaken") or []) for p in peers))
        self.assertEqual(len(_events(self.b.stream, WORK_INTAKE_KIND)), 1)
        items = [i for i in _spool_items(self.b) if i.get("work_id") == wid]
        self.assertEqual(len(items), 1)
        return items[0]

    # 1: spool already empty (old crash: removed before work.pulled) ------------
    def test_spool_gone_before_pulled_requeue_decides_once(self):
        self._intake_once("w1")
        # Simulate the pre-slice-34 window: line already removed, work.pulled not written.
        self.b.spool_path.write_text("")
        self.assertEqual(_pulled(self.b, "w1"), [])
        self.assertEqual(_results(self.b, "w1"), [])

        # Next peer exchange re-queues from own intake memory; then decide once.
        self.b.pull_peers()
        queued = [i for i in _spool_items(self.b) if i.get("work_id") == "w1"]
        self.assertEqual(len(queued), 1)
        rb = self.b.tick()
        self.assertEqual(rb["status"], "denied")
        self.assertFalse(rb["fenced"])
        self.assertEqual(len(_pulled(self.b, "w1")), 1)
        self.assertEqual(len(_results(self.b, "w1")), 1)
        self.assertEqual(len(_auth_decisions(self.b)), 1)

        # Further ticks / requeues must not decide again.
        for _ in range(4):
            self.b.tick()
            self.a.tick()
        self.assertEqual(len(_pulled(self.b, "w1")), 1)
        self.assertEqual(len(_results(self.b, "w1")), 1)
        self.assertEqual(len(_auth_decisions(self.b)), 1)
        self.assertEqual(len(_seen(self.a, "w1", "body-b")), 1)
        self.assertEqual([i for i in _spool_items(self.b) if i.get("work_id") == "w1"], [])

    # 2: work.pulled written, spool line still there ----------------------------
    def test_pulled_already_in_stream_drops_spool_without_second_decision(self):
        self._intake_once("w2")
        # Simulate: work.pulled committed, then crash before drop_first.
        self.b.stream.append(
            WORK_PULLED_KIND,
            {"body_id": "body-b", "work_id": "w2", "origin": "peer_work_intake"},
        )
        self.assertEqual(len(_spool_items(self.b)), 1)
        self.assertEqual(_spool_items(self.b)[0]["work_id"], "w2")

        rb = self.b.tick()
        self.assertEqual(rb["status"], "continue")
        self.assertFalse(rb["fenced"])
        # no second work.pulled; the spool line is dropped without deciding it from the
        # queue. Slice 35: this pulled-but-never-decided item is then decided once by
        # recovery (from own-stream memory), with exactly one result.
        self.assertEqual(len(_pulled(self.b, "w2")), 1)
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(_results(self.b, "w2")), 1)
        self.assertEqual(len(_auth_decisions(self.b)), 1)
        self.assertEqual([i for i in _spool_items(self.b) if i.get("work_id") == "w2"], [])

        # later exchange must not re-queue (handled via work.pulled) nor decide again
        self.b.pull_peers()
        self.assertEqual([i for i in _spool_items(self.b) if i.get("work_id") == "w2"], [])
        self.b.tick()
        self.assertEqual(len(_results(self.b, "w2")), 1)
        self.assertEqual(len(_auth_decisions(self.b)), 1)

    # 3: work.pulled append fails -> do not decide, leave spool ----------------
    def test_pulled_append_failure_leaves_spool_and_skips_decision(self):
        self._intake_once("w3")
        real_append = EventStream.append

        def flaky(stream, kind, payload=None):
            if kind == WORK_PULLED_KIND and stream.root == self.b.stream.root:
                raise OSError("simulated work.pulled failure")
            return real_append(stream, kind, payload)

        with mock.patch.object(EventStream, "append", flaky):
            rb = self.b.loop.tick()
        self.assertEqual(rb["status"], "continue")
        self.assertEqual(rb["reason"], "upstream_pull_not_committed")
        self.assertFalse(rb["fenced"])
        self.assertEqual(_pulled(self.b, "w3"), [])
        self.assertEqual(_results(self.b, "w3"), [])
        self.assertEqual(_auth_decisions(self.b), [])
        self.assertEqual(len([i for i in _spool_items(self.b) if i.get("work_id") == "w3"]), 1)

        # next tick without failure: commit once and decide once
        rb = self.b.tick()
        self.assertEqual(rb["status"], "denied")
        self.assertEqual(len(_pulled(self.b, "w3")), 1)
        self.assertEqual(len(_results(self.b, "w3")), 1)
        self.assertEqual(len(_auth_decisions(self.b)), 1)
        self.a.tick()
        self.assertEqual(len(_seen(self.a, "w3", "body-b")), 1)

    # 4: ordinary local upstream still decides (behaviour largely unchanged) ---
    def test_ordinary_local_upstream_unchanged(self):
        self.b.enqueue({"id": "local-1", "action": "shell"})
        r = self.b.tick()
        self.assertEqual(r["status"], "denied")
        self.assertEqual(_results(self.b), [])
        self.assertEqual(_pulled(self.b), [])
        self.assertEqual(len(_auth_decisions(self.b)), 1)


if __name__ == "__main__":
    unittest.main()
