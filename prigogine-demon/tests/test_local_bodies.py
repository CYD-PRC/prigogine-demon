"""Slice 23: multiple local bodies — peer absence fluctuation, no peer auth."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from prigogine.event_stream import AppendOnlyError, EventStream
from prigogine.local_bodies import (
    LocalColony,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    iter_peer_events,
    PeerAbsent,
)


def _stream_blob(stream_root: Path) -> bytes:
    blob = b""
    seg = stream_root / "segments"
    if not seg.is_dir():
        return blob
    for p in sorted(seg.glob("segment-*.jsonl")):
        with open(p, "rb") as fh:
            blob += fh.read()
    return blob


def _kinds(stream: EventStream) -> list[str]:
    return [e.kind for e, _, _ in stream.iter_events()]


class TestLocalBodies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_three_bodies_created(self):
        self.assertEqual(set(self.colony.bodies), {"body-a", "body-b", "body-c"})
        for body in self.colony.bodies.values():
            self.assertFalse(body.loop.fenced)
            self.assertEqual(len(body.peers), 2)

    def test_peer_stream_missing_others_continue_not_fenced(self):
        """One peer stream gone: the other two keep ticking; absence is fluctuation."""
        # Remove body-c's stream so a/b see a missing peer store.
        # Tick only a and b (the two that still have streams). body-c's own
        # EventStream object would need its segments dir back before it can append;
        # that is a separate local recovery, not a global fence.
        shutil.rmtree(self.root / "body-c" / "stream")
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")

        ra = a.tick()
        rb = b.tick()

        self.assertFalse(ra["fenced"])
        self.assertFalse(rb["fenced"])
        self.assertEqual(ra["status"], "continue")  # no upstream work
        self.assertEqual(rb["status"], "continue")

        # Each records peer.absent for body-c
        def peer_c(r):
            return [p for p in r["peers"] if p["peer_id"] == "body-c"][0]

        self.assertEqual(peer_c(ra)["reason"], "peer_absent")
        self.assertEqual(peer_c(rb)["reason"], "peer_absent")
        self.assertFalse(peer_c(ra)["fenced"])
        self.assertFalse(peer_c(rb)["fenced"])

        self.assertIn(PEER_ABSENT_KIND, _kinds(a.stream))
        self.assertIn(PEER_ABSENT_KIND, _kinds(b.stream))
        self.assertGreaterEqual(a.state.state.peer_absent_count, 1)
        self.assertGreaterEqual(b.state.state.peer_absent_count, 1)

        # Peer b still readable from a: not absent
        peer_b = [p for p in ra["peers"] if p["peer_id"] == "body-b"][0]
        self.assertEqual(peer_b["status"], "ok")

    def test_peer_absent_is_fluctuation_not_fence_across_ticks(self):
        shutil.rmtree(self.root / "body-c" / "stream")
        a = self.colony.body("body-a")
        results = a.run(ticks=3)
        for r in results:
            self.assertFalse(r["fenced"])
            c = [p for p in r["peers"] if p["peer_id"] == "body-c"][0]
            self.assertEqual(c["reason"], "peer_absent")
            self.assertFalse(c["fenced"])
        # slice 29: peer absence is recorded as an edge, once per absence.
        self.assertEqual(a.state.state.peer_absent_count, 1)

    def test_peer_claimed_gear_cannot_authorize(self):
        """Body A claims gear 2 in its own stream; peer B publishes gear 4; A denies shell."""
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")

        a.set_own_gear(2, source="test")
        # Peer B claims a high gear in *its own* stream (and would claim in work).
        b.set_own_gear(4, source="peer_claim")
        b.stream.append(
            "auth.decision",
            {
                "body_id": "body-b",
                "allowed": True,
                "server_gear": 4,
                "claimed_gear": 4,
                "action": "shell",
                "reason": "peer_self_report",
            },
        )

        # A observes B's tail (including gear 4 claim), then tries shell.
        a.enqueue({"id": "x1", "action": "shell", "claimed_gear": 4})
        r = a.tick()

        self.assertEqual(r["status"], "denied")
        self.assertFalse(r["fenced"])
        # slice 24: A's own gear.set(2) is only a claim, and no audit cross-check is
        # bound -> server gear unknown -> deny (no fallback to 2 or default 1).
        self.assertEqual(r["decision"]["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["decision"]["server_gear"])
        self.assertEqual(r["decision"]["claimed_gear"], 4)
        # Neither own nor peer claims reached the derived server gear
        self.assertEqual(a.state.server_gear, 1)
        self.assertEqual(a.state.state.last_claimed_gear, 2)
        self.assertGreaterEqual(a.state.state.peer_observed_count, 1)
        self.assertIn(PEER_OBSERVED_KIND, _kinds(a.stream))

        # Observed payloads may *mention* peer gear 4, but never as authority.
        observed = [
            e
            for e, _, _ in a.stream.iter_events()
            if e.kind == PEER_OBSERVED_KIND
        ]
        self.assertTrue(
            any(o.payload.get("peer_claimed_server_gear") == 4 for o in observed)
        )

    def test_each_body_stream_append_only(self):
        for bid, body in self.colony.bodies.items():
            body.set_own_gear(1)
            snaps = []
            for i in range(4):
                body.stream.append("probe", {"i": i, "body": bid})
                snaps.append(_stream_blob(body.root / "stream"))
            for earlier, later in zip(snaps, snaps[1:]):
                self.assertTrue(later.startswith(earlier), bid)
            for method in ("rewrite", "delete_event", "truncate"):
                with self.assertRaises(AppendOnlyError):
                    getattr(body.stream, method)()

    def test_iter_peer_events_does_not_create_store(self):
        missing = self.root / "no-such-peer"
        with self.assertRaises(PeerAbsent):
            list(iter_peer_events(missing))
        self.assertFalse(missing.exists())

    def test_upstream_absent_on_one_does_not_fence_others(self):
        """body-a has no spool; body-b has work. Both unfenced; b can proceed."""
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        b.set_own_gear(3)
        b.enqueue({"id": "w1", "action": "execute_file", "claimed_gear": 4})

        ra = a.tick()
        rb = b.tick()

        self.assertEqual(ra["reason"], "upstream_absent")
        self.assertFalse(ra["fenced"])
        # slice 24: b's own gear.set(3) is only a claim; no audit cross-check -> denied.
        # Denied is not fenced: b keeps ticking.
        self.assertEqual(rb["status"], "denied")
        self.assertEqual(rb["reason"], "unknown_or_missing_server_gear")
        self.assertFalse(rb["fenced"])
        # a still recorded peer observations / ok for b, not fenced by a's absence
        self.assertTrue(all(not p["fenced"] for p in ra["peers"]))

    def test_body_with_wiped_stream_self_heals_and_continues(self):
        """Wiped local stream is local recovery, not a colony fence."""
        c = self.colony.body("body-c")
        shutil.rmtree(self.root / "body-c" / "stream")
        self.assertFalse((self.root / "body-c" / "stream").exists())
        rc = c.tick()
        self.assertFalse(rc["fenced"])
        self.assertEqual(rc["status"], "continue")
        self.assertEqual(rc["reason"], "upstream_absent")
        self.assertTrue((self.root / "body-c" / "stream" / "segments").is_dir())
        # a still sees c eventually after heal on next tick of a
        ra = self.colony.body("body-a").tick()
        # first a tick while c was gone may have recorded absent; after heal, peer ok or absent then ok
        self.assertFalse(ra["fenced"])

    def test_no_shared_centre_state_file(self):
        """Colony root has only per-body dirs; no centre.json / quorum file."""
        self.colony.tick_all()
        top = {p.name for p in self.root.iterdir()}
        self.assertEqual(top, {"body-a", "body-b", "body-c"})
        for name in ("centre.json", "center.json", "quorum.json", "global_state.json"):
            self.assertFalse((self.root / name).exists())


if __name__ == "__main__":
    unittest.main()
