"""Slice 27: work flowing between local bodies (not reconciliation).

A appends work.offer to its own stream. B reads A's tail, appends work.intake to its
own stream and queues the work in its own local upstream, once per work id. The intake
memory is B's own irreversible stream; the peer cursor is discardable. Intaken work is
authorized only by B's cross-checked server gear.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.local_bodies import (  # noqa: E402
    LocalColony,
    PEER_ABSENT_KIND,
    WORK_INTAKE_KIND,
    WORK_OFFER_KIND,
    WORK_PULLED_KIND,
)


def _events(stream, kind=None):
    return [e for e, _, _ in stream.iter_events() if kind is None or e.kind == kind]


def _intakes(body, wid=None):
    out = _events(body.stream, WORK_INTAKE_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    return out


def _offers(body, wid=None):
    out = _events(body.stream, WORK_OFFER_KIND)
    if wid is not None:
        out = [e for e in out if e.payload.get("work_id") == wid]
    return out


def _spool_items(body):
    if not body.spool_path.exists():
        return []
    items = []
    with open(body.spool_path, "rb") as fh:
        for raw in fh:
            if raw.strip():
                items.append(json.loads(raw))
    return items


def _peer(result, peer_id):
    return [p for p in result["peers"] if p["peer_id"] == peer_id][0]


class WorkFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    # 1: A offers, B intakes once ---------------------------------------
    def test_a_offers_b_intakes_once(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.offer_work("w1", action="observe")
        self.assertEqual(len(_offers(a, "w1")), 1)

        rb = b.pull_peers()  # exchange only; B's own loop has not pulled yet
        self.assertEqual(_peer({"peers": rb}, "body-a")["intaken"], ["w1"])
        intakes = _intakes(b, "w1")
        self.assertEqual(len(intakes), 1)
        self.assertEqual(intakes[0].payload["from_peer"], "body-a")
        # in B's own local upstream
        queued = [i for i in _spool_items(b) if i.get("work_id") == "w1"]
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["origin"], "peer_work_intake")
        # offer is still in A's stream (irreversible, not moved)
        self.assertEqual(len(_offers(a, "w1")), 1)
        # B did not write into A's stream
        self.assertEqual(_intakes(a), [])

        # B's loop pulls it: work.pulled recorded in B's own stream
        r = b.loop.tick()
        self.assertFalse(r["fenced"])
        self.assertEqual(len(_events(b.stream, WORK_PULLED_KIND)), 1)

    # 2: cursor deleted, re-read, no duplicate intake --------------------
    def test_cursor_deleted_reread_no_duplicate_intake(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.offer_work("w2", action="observe")
        b.tick()
        self.assertEqual(len(_intakes(b, "w2")), 1)

        b.discard_peer_cursors()
        self.assertFalse(b.peer_cursors_path.exists())
        r = b.tick()
        pa = _peer(r, "body-a")
        self.assertEqual(pa["status"], "ok")
        # slice 28: B re-read A's tail, but already-observed peer events are not
        # re-recorded as new peer.observed (no observation duplicates on cursor loss).
        self.assertEqual(pa["observed"], 0)
        self.assertGreaterEqual(pa["already_observed_skipped"], 1)  # it did re-read A's tail
        self.assertEqual(pa["intaken"], [])
        self.assertGreaterEqual(pa["duplicate_offers_skipped"], 1)
        self.assertEqual(len(_intakes(b, "w2")), 1)
        # and it was not re-queued into B's local upstream either
        self.assertEqual([i for i in _spool_items(b) if i.get("work_id") == "w2"], [])

        # repeat: still once
        b.discard_peer_cursors()
        b.tick()
        self.assertEqual(len(_intakes(b, "w2")), 1)

    def test_same_work_id_offered_by_two_peers_intaken_once(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        c = self.colony.body("body-c")
        a.offer_work("w-shared")
        c.offer_work("w-shared")
        b.pull_peers()
        self.assertEqual(len(_intakes(b, "w-shared")), 1)
        self.assertEqual(len([i for i in _spool_items(b) if i.get("work_id") == "w-shared"]), 1)

    # 3: B absent: A continues, offer stays in A's stream ----------------
    def test_b_absent_a_continues_offer_stays_in_a_stream(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        hidden = self.root / "_hidden-b-stream"
        shutil.move(str(self.root / "body-b" / "stream"), str(hidden))

        a.offer_work("w3", action="observe")
        for _ in range(3):
            ra = a.tick()
            self.assertFalse(ra["fenced"])
            self.assertEqual(_peer(ra, "body-b")["reason"], "peer_absent")
        self.assertIn(PEER_ABSENT_KIND, [e.kind for e in _events(a.stream)])
        self.assertEqual(len(_offers(a, "w3")), 1)

        # B returns with its stream intact; reads A's tail from its cursor
        shutil.move(str(hidden), str(self.root / "body-b" / "stream"))
        rb = b.tick()
        self.assertFalse(rb["fenced"])
        self.assertEqual(_peer(rb, "body-a")["status"], "ok")
        self.assertEqual(len(_intakes(b, "w3")), 1)
        self.assertEqual(len(_offers(a, "w3")), 1)

    # 4: offer claiming high gear cannot let B pass shell -----------------
    def test_offer_claiming_gear_4_cannot_let_b_pass_shell_unbound(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.offer_work("w4", action="shell", claimed_gear=4)
        r = b.tick()
        self.assertEqual(len(_intakes(b, "w4")), 1)
        self.assertTrue(_intakes(b, "w4")[0].payload.get("offer_gear_is_claim"))
        self.assertEqual(_intakes(b, "w4")[0].payload.get("offer_claimed_gear"), 4)
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "unknown_or_missing_server_gear")
        self.assertIsNone(r["server_gear"])
        self.assertEqual(r["decision"]["claimed_gear"], 4)
        self.assertFalse(r["fenced"])


class WorkFlowAuditedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root / "colony")

    def tearDown(self):
        self.tmp.cleanup()

    def test_offer_claiming_gear_4_bound_cross_check_server_2_denies_then_server_4_allows(self):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch

        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        d, ap = make_chain("s27_bound")
        b.bind_audit(AuditedGearDecider(ap))
        _server_switch(d, ap, 2)

        a.offer_work("w5", action="shell", claimed_gear=4)
        r = b.tick()
        self.assertEqual(len(_intakes(b, "w5")), 1)
        self.assertEqual(r["status"], "denied")
        self.assertEqual(r["reason"], "server_gear_below_required")
        self.assertEqual(r["server_gear"], 2)
        self.assertFalse(r["fenced"])

        # a new offer, server raises to 4 -> B's own cross-check allows
        _server_switch(d, ap, 4)
        a.offer_work("w6", action="shell", claimed_gear=4)
        r = b.tick()
        self.assertEqual(len(_intakes(b, "w6")), 1)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["server_gear"], 4)

    # 5: no shared centre -------------------------------------------------
    def test_three_bodies_no_shared_centre_file(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        c = self.colony.body("body-c")
        a.offer_work("w7")
        b.offer_work("w8")
        for body in (a, b, c):
            body.tick()
            body.discard_peer_cursors()
            body.tick()
        top = {p.name for p in (self.root / "colony").iterdir()}
        self.assertEqual(top, {"body-a", "body-b", "body-c"})
        names = {p.name for p in (self.root / "colony").rglob("*") if p.is_file()}
        for bad in ("ledger", "centre", "center", "quorum", "global", "intakes.json",
                    "work_ids"):
            self.assertFalse(any(bad in n for n in names), bad)
        # each receiver took each offered id once
        self.assertEqual(len(_intakes(b, "w7")), 1)
        self.assertEqual(len(_intakes(c, "w7")), 1)
        self.assertEqual(len(_intakes(c, "w8")), 1)
        self.assertEqual(len(_intakes(a, "w8")), 1)


class WorkFlowBacklogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.colony = LocalColony.create(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lost_spool_after_intake_requeued_from_own_stream_once(self):
        a = self.colony.body("body-a")
        b = self.colony.body("body-b")
        a.offer_work("w9")
        b.pull_peers()
        self.assertEqual(len(_intakes(b, "w9")), 1)
        b.spool_path.unlink()  # local upstream spool lost before B pulled it
        b.discard_peer_cursors()
        b.pull_peers()
        self.assertEqual(len(_intakes(b, "w9")), 1)
        self.assertEqual(len([i for i in _spool_items(b) if i.get("work_id") == "w9"]), 1)
        b.loop.tick()  # pulled
        b.pull_peers()
        self.assertEqual([i for i in _spool_items(b) if i.get("work_id") == "w9"], [])
        self.assertEqual(len(_intakes(b, "w9")), 1)


if __name__ == "__main__":
    unittest.main()
