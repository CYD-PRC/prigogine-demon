"""Slice 36: an orphan whose audit decision may predate item ids is not decided twice.

Audit AUTH_DECISION / WORK_DONE / POLL_OK written before slice 35 carry no details.item_id,
so recovery cannot tell "this orphan was decided" from "never decided". For a body bound to
an audit chain, any item-less audit record that could plausibly be this item's (same body,
not a different action, not provably older than the pull) makes the orphan unconfirmable:
no decision; slice 37 gives it exactly one explicit work.result with outcome
"unconfirmable" (never done / denied / authorized). Late outcome beats a second decision.
"""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
AC = ROOT / "audit_chain"
for p in (str(ROOT), str(AC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.local_bodies import LocalColony  # noqa: E402
from tests.test_pulled_gets_outcome import (  # noqa: E402
    _events, _results, _audit_count, _pull_only,
)


def _audit_events(ap, event_type=None):
    from streaming_chain import iter_segment_events, segment_paths
    out = []
    for path in segment_paths(ap.seg_dir):
        for ev, _s, _e in iter_segment_events(path):
            if event_type is None or ev.get("event_type") == event_type:
                out.append(ev)
    return out


def _audit_signature(ap):
    from streaming_chain import segment_paths
    sig = []
    for path in segment_paths(ap.seg_dir):
        st = path.stat()
        sig.append((path.name, st.st_size, st.st_mtime_ns))
    return tuple(sig), sorted(q.name for q in ap.seg_dir.parent.iterdir())


class LegacyUndecidableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "colony"
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        self.tmp.cleanup()

    def _bind(self, name, gear=4):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        d, ap = make_chain(name)
        self.dec = AuditedGearDecider(ap)
        self.b.bind_audit(self.dec)
        _server_switch(d, ap, gear)
        return ap

    def _legacy_decision(self, action="shell", body_id="body-b"):
        """A decision as written before slice 35: no details.item_id."""
        r = self.dec.decide_from_chain(action=action, body_id=body_id)
        assert r.audit_recorded
        return r.audit_event_id

    def _pull(self, wid, action="shell"):
        self.a.offer_work(wid, action=action)
        self.b.pull_peers()
        return _pull_only(self.b)

    # --- the gap ---------------------------------------------------------

    def test_legacy_itemless_decision_after_pull_orphan_is_skipped_not_redecided(self):
        ap = self._bind("s36_after")
        self._pull("g1")
        legacy_id = self._legacy_decision()  # the "lost" decision of g1, no item_id
        auth_n = _audit_count(ap, "AUTH_DECISION")
        sig = _audit_signature(ap)

        rb = self.b.tick()
        rec = rb["recovery"]
        self.assertEqual(rec["status"], "recovered")  # slice 37: explicit outcome
        self.assertEqual(rec["mode"], "unconfirmable")
        self.assertTrue(rec["unconfirmable"])
        self.assertEqual(rec["legacy_event_id"], legacy_id)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        res = _results(self.b, "g1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "unconfirmable")
        self.assertFalse(rb["fenced"])
        self.assertEqual(_audit_signature(ap), sig)  # audit untouched (read-only)

        for _ in range(5):
            self.b.tick()
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(len(_results(self.b, "g1")), 1)

    def test_stays_skipped_across_a_fresh_localbody(self):
        ap = self._bind("s36_fresh")
        self._pull("f1")
        self._legacy_decision()
        auth_n = _audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        # same on-disk body, new object: no in-memory memory survives
        fresh = LocalColony.create(self.root).body("body-b")
        from audited_decision import AuditedGearDecider
        fresh.bind_audit(AuditedGearDecider(ap))
        for _ in range(4):
            rb = fresh.tick()
            self.assertNotEqual((rb.get("recovery") or {}).get("mode"), "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        res = _results(fresh, "f1")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].payload["outcome"], "unconfirmable")

    def test_own_stream_note_at_most_once_per_orphan(self):
        self._bind("s36_note")
        self._pull("n1")
        self._legacy_decision()
        for _ in range(6):
            self.b.tick()
        notes = _events(self.b.stream, "work.recovery.skipped")
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].payload["work_id"], "n1")
        self.assertFalse(notes[0].payload["decided"])
        self.assertFalse(notes[0].payload["result_is_authorization"])
        # a fresh process rescans once but must not write a second note
        fresh = LocalColony.create(self.root).body("body-b")
        from audited_decision import AuditedGearDecider
        fresh.bind_audit(AuditedGearDecider(self.dec.appender))
        for _ in range(4):
            fresh.tick()
        self.assertEqual(len(_events(fresh.stream, "work.recovery.skipped")), 1)

    def test_idle_after_skip_does_not_grow_the_stream(self):
        self._bind("s36_idle")
        self._pull("i1")
        self._legacy_decision()
        for _ in range(4):
            self.colony.tick_all()
        before = {k: v.stream.count_events() for k, v in self.colony.bodies.items()}
        for _ in range(6):
            self.colony.tick_all()
        self.assertEqual({k: v.stream.count_events() for k, v in self.colony.bodies.items()}, before)

    # --- what must not block ----------------------------------------------

    def test_itemless_events_strictly_before_the_pull_do_not_block(self):
        ap = self._bind("s36_before")
        self._legacy_decision()
        time.sleep(0.05)
        self._pull("b1")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        with mock.patch("audited_decision.LEGACY_CLOCK_MARGIN_S", 0.0):
            rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)
        self.assertEqual(len(_results(self.b, "b1")), 1)

    def test_clock_margin_keeps_near_before_events_blocking(self):
        ap = self._bind("s36_margin")
        self._legacy_decision()
        time.sleep(0.05)
        self._pull("m1")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()  # default margin (minutes) covers a clock that stepped back
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_other_bodys_or_other_actions_item_less_decision_does_not_block(self):
        ap = self._bind("s36_other")
        self._pull("o1", action="shell")
        self._legacy_decision(action="shell", body_id="body-z")      # someone else
        self._legacy_decision(action="observe", body_id="body-b")    # a different action
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_new_attributed_decisions_never_look_legacy(self):
        """Peer decisions carry item_id and local ones item_scope: neither blocks a later orphan."""
        ap = self._bind("s36_attr")
        self.a.offer_work("p1", action="shell")
        self.assertEqual(self.b.tick()["status"], "ok")  # decided + completed normally
        evs = _audit_events(ap, "AUTH_DECISION")
        self.assertTrue(any(e["details"].get("item_id") == "p1" for e in evs))
        self._pull("p2")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)

    def test_local_item_decision_is_marked_item_scope_local(self):
        ap = self._bind("s36_scope")
        r = self.b.loop._decide({"id": "l1", "action": "shell"}, 0)
        self.assertEqual(r["status"], "ok")
        ev = _audit_events(ap, "AUTH_DECISION")[-1]
        self.assertEqual(ev["details"].get("item_scope"), "local")
        self.assertNotIn("item_id", ev["details"])
        # and it does not make a later orphan unconfirmable
        self._pull("l2")
        self.assertEqual(self.b.tick()["recovery"]["mode"], "redecided")

    def test_item_id_match_wins_over_legacy_records(self):
        ap = self._bind("s36_match")
        self.a.offer_work("w1", action="shell")
        from tests.test_pulled_gets_outcome import _fail_results
        with _fail_results(self.b, times=1):
            self.b.tick()  # decided (with item_id), result append failed
        self._legacy_decision()  # an unrelated item-less decision after the pull
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual(len(_results(self.b, "w1")), 1)
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_other_orphans_still_recovered_and_rotation_moves_on(self):
        ap = self._bind("s36_rot")
        self._pull("x1")
        self._legacy_decision()  # blocks x1 (and x2: same body/action, after pull)
        self._pull("x2", action="observe")  # different action: not blocked by the shell record
        auth_n = _audit_count(ap, "AUTH_DECISION")
        seen_modes = []
        for _ in range(4):
            rb = self.b.tick()
            if rb.get("recovery"):
                seen_modes.append(rb["recovery"].get("mode") or rb["recovery"].get("status"))
        self.assertIn("unconfirmable", seen_modes)
        self.assertIn("redecided", seen_modes)
        self.assertEqual(len(_results(self.b, "x2")), 1)
        r1 = _results(self.b, "x1")
        self.assertEqual(len(r1), 1)
        self.assertEqual(r1[0].payload["outcome"], "unconfirmable")
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n + 1)  # only x2's decision

    # --- unchanged behaviours ----------------------------------------------

    def test_body_without_audit_is_unaffected(self):
        self.a.offer_work("k1", action="shell")
        self.b.pull_peers()
        _pull_only(self.b)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(_results(self.b, "k1")), 1)
        self.assertEqual(_events(self.b.stream, "work.recovery.skipped"), [])

    def test_scan_io_error_is_still_skip(self):
        ap = self._bind("s36_io")
        self._pull("e1")
        auth_n = _audit_count(ap, "AUTH_DECISION")
        with mock.patch("audited_decision.find_item_records", side_effect=OSError("io")):
            rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertNotIn("unconfirmable", rb["recovery"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        rb = self.b.tick()  # IO error is transient, not memoised as unconfirmable
        self.assertEqual(rb["recovery"]["mode"], "redecided")

    def test_legacy_without_timestamp_cannot_be_bounded_and_blocks(self):
        from audited_decision import _legacy_candidate
        ev = {"event_type": "AUTH_DECISION", "actor": "body-b", "details": {"action": "shell"}}
        self.assertTrue(_legacy_candidate(ev, ev["details"], body_id="body-b",
                                          action="shell", since_ts=1000.0))
        ev["timestamp"] = "yesterday"
        self.assertTrue(_legacy_candidate(ev, ev["details"], body_id="body-b",
                                          action="shell", since_ts=1000.0))
        ev["timestamp"] = 10.0
        self.assertFalse(_legacy_candidate(ev, ev["details"], body_id="body-b",
                                           action="shell", since_ts=1000.0 + 1000))
        self.assertTrue(_legacy_candidate(ev, ev["details"], body_id="body-b",
                                          action="shell", since_ts=None))

    def test_legacy_work_done_item_less_after_pull_blocks(self):
        ap = self._bind("s36_wd")
        self._pull("d1")
        from audited_decision import record_followup
        rec = record_followup(ap, "WORK_DONE", {"body_id": "body-b", "action": "shell"},
                              body_id="body-b")
        self.assertTrue(rec.recorded)
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertTrue(rb["recovery"]["unconfirmable"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)


if __name__ == "__main__":
    unittest.main()
