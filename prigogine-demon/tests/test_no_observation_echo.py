"""Slice 28: no observation echo between local bodies.

A peer's peer.observed is never re-recorded as this body's peer.observed. A peer's
peer.absent is observed once per (peer, absent-about body). Other peer events are
observed once per peer event id, with the memory in this body's own stream. The cursor
still advances past skipped echoes; intake stays once; absence never fences.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "audit_chain")):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.local_bodies import (  # noqa: E402
    LocalColony,
    PeerRef,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    WORK_INTAKE_KIND,
)


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _observed(body):
    return _events(body.stream, PEER_OBSERVED_KIND)


def _observed_of(body, peer_kind):
    return [e for e in _observed(body) if e.payload.get("peer_kind") == peer_kind]


def _intakes(body, wid=None):
    out = _events(body.stream, WORK_INTAKE_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    return out


class NoObservationEchoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    # 1: many rounds, no observation-of-observation ----------------------
    def test_many_rounds_no_observation_of_observation(self):
        a = self.colony.body("body-a")
        a.offer_work("w1", action="observe")
        counts = []
        echo_of_echo = []
        for _ in range(10):
            results = self.colony.tick_all()
            for r in results.values():
                self.assertFalse(r["fenced"])
            counts.append({bid: len(_observed(b)) for bid, b in self.colony.bodies.items()})
            echo_of_echo.append(
                sum(len(_observed_of(b, PEER_OBSERVED_KIND)) for b in self.colony.bodies.values())
            )
        # nobody ever records "I saw you observe"
        self.assertEqual(echo_of_echo, [0] * 10)
        # before slice 28: round 6 already a=7243 b=11728 c=18986 and doubling each round.
        # Now growth is only new upstream.absent fluctuation records (linear, small).
        for bid in self.colony.bodies:
            per_round = [c[bid] for c in counts]
            for prev, cur in zip(per_round[2:], per_round[3:]):
                self.assertLessEqual(cur - prev, 4, (bid, per_round))
            self.assertLess(per_round[-1], 60, (bid, per_round))

    # 2: work.offer observed once, intaken once --------------------------
    def test_work_offer_observed_and_intaken_once(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        c = self.colony.body("body-c")
        a.offer_work("w2", action="observe")
        for _ in range(6):
            self.colony.tick_all()
        offer_ids = {e.event_id for e in _events(a.stream, "work.offer")}
        self.assertEqual(len(offer_ids), 1)
        for receiver in (b, c):
            seen = [e for e in _observed_of(receiver, "work.offer")
                    if e.payload.get("peer_event_id") in offer_ids]
            self.assertEqual(len(seen), 1, receiver.body_id)
            self.assertEqual(len(_intakes(receiver, "w2")), 1, receiver.body_id)

    # 3: cursor discarded: re-read does not duplicate observations -------
    def test_cursor_deleted_no_duplicate_observation(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.offer_work("w3", action="observe")
        a.stream.append("work.done", {"body_id": "body-a", "action": "observe"})
        self.colony.tick_all()
        def of_a():
            return [e.payload.get("peer_event_id") for e in _observed(b)
                    if e.payload.get("peer_id") == "body-a"]

        before = of_a()
        self.assertGreaterEqual(len(before), 2)
        for _ in range(3):
            b.discard_peer_cursors()
            r = b.tick()
            pa = [p for p in r["peers"] if p["peer_id"] == "body-a"][0]
            self.assertEqual(pa["status"], "ok")
            self.assertGreaterEqual(pa["already_observed_skipped"], 1)
        self.assertEqual(of_a(), before)
        # no peer event is observed twice by B, from any peer
        ids = [(e.payload.get("peer_id"), e.payload.get("peer_event_id")) for e in _observed(b)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(_intakes(b, "w3")), 1)

    # 4: peer absent: observed once, own absent records keep flowing -----
    def test_peer_absent_observed_once_and_not_fenced(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        shutil.rmtree(self.root / "body-c" / "stream")
        for _ in range(5):
            ra = a.tick()  # only a and b tick; c stays absent
            rb = b.tick()
            self.assertFalse(ra["fenced"])
            self.assertFalse(rb["fenced"])
            for r in (ra, rb):
                pc = [p for p in r["peers"] if p["peer_id"] == "body-c"][0]
                self.assertEqual(pc["reason"], "peer_absent")
        # own first-hand absence records: slice 29 records the absence edge once;
        # the continuing absence is not re-recorded every tick (slice 28 said each tick).
        self.assertEqual(len(_events(a.stream, PEER_ABSENT_KIND)), 1)
        self.assertEqual(len(_events(b.stream, PEER_ABSENT_KIND)), 1)
        # observing the peer's absence: once, not once per tick
        a_sees_b_absent = [e for e in _observed_of(a, PEER_ABSENT_KIND)
                           if e.payload.get("peer_id") == "body-b"]
        b_sees_a_absent = [e for e in _observed_of(b, PEER_ABSENT_KIND)
                           if e.payload.get("peer_id") == "body-a"]
        self.assertEqual(len(a_sees_b_absent), 1)
        self.assertEqual(a_sees_b_absent[0].payload.get("peer_absent_about"), "body-c")
        self.assertEqual(len(b_sees_a_absent), 1)

    # 5: echo skipped, but a later work.offer behind it is still intaken --
    def test_echo_skipped_offer_after_echo_intaken_once_cursor_advances(self):
        b = self.colony.body("body-b")
        a = self.colony.body("body-a")
        # craft A's stream: echo, echo, offer, echo, offer(same id)
        a.stream.append(PEER_OBSERVED_KIND, {"peer_id": "body-c", "peer_event_id": "x1",
                                             "peer_kind": "work.done"})
        a.stream.append(PEER_OBSERVED_KIND, {"peer_id": "body-c", "peer_event_id": "x2",
                                             "peer_kind": PEER_OBSERVED_KIND})
        a.offer_work("w5", action="observe")
        a.stream.append(PEER_OBSERVED_KIND, {"peer_id": "body-c", "peer_event_id": "x3",
                                             "peer_kind": "auth.decision"})
        a.offer_work("w5", action="observe")
        a_events = _events(a.stream)
        r = b.pull_peers()
        pa = [p for p in r if p["peer_id"] == "body-a"][0]
        self.assertEqual(pa["echo_skipped"], 3)
        self.assertEqual(pa["intaken"], ["w5"])
        self.assertEqual(pa["duplicate_offers_skipped"], 1)
        self.assertEqual(len(_observed_of(b, PEER_OBSERVED_KIND)), 0)
        self.assertEqual(len(_observed_of(b, "work.offer")), 2)  # two distinct offer events
        # cursor advanced to the end of A's stream
        import json
        cur = json.loads(b.peer_cursors_path.read_text())
        self.assertEqual(cur["body-a"]["last_event_id"], a_events[-1].event_id)
        # next pull: nothing new, no re-intake
        r2 = b.pull_peers()
        pa2 = [p for p in r2 if p["peer_id"] == "body-a"][0]
        self.assertEqual(pa2["observed"], 0)
        self.assertEqual(pa2["echo_skipped"], 0)
        self.assertEqual(len(_intakes(b, "w5")), 1)

    # 6: substantial events still observed once each ---------------------
    def test_substantial_events_observed_once_each(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.set_own_gear(4, source="claim")
        a.stream.append("auth.decision", {"body_id": "body-a", "allowed": False})
        a.stream.append("work.done", {"body_id": "body-a", "action": "observe"})
        a.offer_work("w6")
        for _ in range(4):
            self.colony.tick_all()
        kinds = Counter(e.payload.get("peer_kind") for e in _observed(b)
                        if e.payload.get("peer_id") == "body-a")
        for k in ("gear.set", "auth.decision", "work.done", "work.offer"):
            self.assertEqual(kinds.get(k), 1, (k, kinds))
        # a peer gear.set claim is still only observed, never authority
        self.assertEqual(b.state.server_gear, 1)


if __name__ == "__main__":
    unittest.main()
