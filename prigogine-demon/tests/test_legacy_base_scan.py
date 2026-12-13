"""Slice 40: the recovery's audit scan also covers the base events.json, read-only.

Before slice 40, find_item_records read only the audit segments, so a decision written
in the old base events.json was invisible: an orphan could be decided a second time,
and an item_id decision / completion in the base was missed.

Now base events are read first, then the segments, de-duplicated by event_id:
- base missing (not a dangling symlink): no base, nothing to read there.
- base present but unreadable / truncated / malformed / changed while read, or an
  event_id repeated with different content: unknown -> skip this round, no result,
  no decision, retried next tick, never fenced.
"""

from __future__ import annotations

import json
import os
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

from prigogine.local_bodies import LocalBody, LocalColony  # noqa: E402
from tests.test_pulled_gets_outcome import (  # noqa: E402
    _events, _results, _audit_count, _pull_only,
)
from tests.test_legacy_undecidable import _audit_events  # noqa: E402


def _base_events(ap):
    from audited_decision import iter_base_events_strict
    return list(iter_base_events_strict(ap.base))


def _all_audit_count(ap, event_type):
    """Count in base + segments (no dedupe needed for freshly written events)."""
    try:
        n = sum(1 for e in _base_events(ap) if e.get("event_type") == event_type) \
            if ap.base.exists() else 0
    except Exception:
        n = 0  # base unreadable / corrupt: count segments only
    return n + _audit_count(ap, event_type)


def _files_sig(ap):
    out = {}
    for p in [ap.base] + sorted(ap.seg_dir.glob("*")) + [ap.ckpt]:
        if p.is_file():
            st = p.stat()
            out[str(p)] = (p.read_bytes(), st.st_mtime_ns)
    out["listing"] = sorted(q.name for q in ap.base.parent.rglob("*"))
    return out


class LegacyBaseScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "colony"
        self.colony = LocalColony.create(self.root)
        self.a = self.colony.body("body-a")
        self.b = self.colony.body("body-b")

    def tearDown(self):
        try:
            os.chmod(self.ap.base, 0o644)
        except Exception:
            pass
        self.tmp.cleanup()

    # --- helpers ----------------------------------------------------------
    def _bind(self, name, gear=4, audit_results=False):
        from test_incremental_append import make_chain
        from audited_decision import AuditedGearDecider
        from tests.test_local_gear_not_authority import _server_switch
        self.chain_dir, ap = make_chain(name)
        self.ap = ap
        self.dec = AuditedGearDecider(ap)
        self.b.bind_audit(self.dec)
        self.b.loop.audit_results = audit_results
        _server_switch(self.chain_dir, ap, gear)
        return ap

    def _legacy_decision(self, action="shell", body_id="body-b"):
        r = self.dec.decide_from_chain(action=action, body_id=body_id)
        assert r.audit_recorded
        return r.audit_event_id

    def _followup(self, et, auth_id, item_id, **extra):
        from audited_decision import record_followup
        auth = [e for e in _audit_events(self.ap, "AUTH_DECISION") if e["event_id"] == auth_id][0]
        d = {"body_id": "body-b", "action": "shell", "auth_event_id": auth_id,
             "auth_hash": auth["hash"], "item_id": item_id}
        d.update(extra)
        r = record_followup(self.ap, et, d, body_id="body-b")
        assert r.recorded
        return r.event_id

    def _write_base(self, events=None, transform=None):
        """Test-only construction of a historical base (the runtime never rewrites it)."""
        data = json.loads(self.ap.base.read_text())
        if events is not None:
            data["events"] = events
        if transform is not None:
            data = transform(data)
        self.ap.base.write_text(json.dumps(data))

    def _move_to_base(self, pred, *, timestamp="keep", drop_from_segments=True):
        """Take segment events matching pred and append copies to the base (as if they
        had been written before segmentation). Optionally remove them from segments.
        Keep timestamp/hash by default so the historical fixture remains a valid chain;
        timestamp="now" is available only for tests that deliberately mutate it."""
        from streaming_chain import iter_segment_events, segment_paths
        moved = []
        for path in segment_paths(self.ap.seg_dir):
            keep = []
            for ev, _s, _e in iter_segment_events(path):
                if pred(ev):
                    cp = dict(ev)
                    if timestamp == "keep":
                        pass
                    elif timestamp == "now":
                        cp["timestamp"] = time.time()
                    elif timestamp is None:
                        cp.pop("timestamp", None)
                    moved.append(cp)
                    if drop_from_segments:
                        continue
                keep.append(ev)
            path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in keep))
        base = _base_events(self.ap)
        current_base = base + moved
        self._write_base(current_base)
        if timestamp is None:
            self._rechain_fixture(current_base)
        return moved

    def _rechain_fixture(self, current_base):
        """Make a deliberately timestamp-less legacy fixture a valid self-hash chain.

        Only the test fixture is rewritten. Production readers still reject an event
        whose timestamp was removed without recomputing its declared hash and successors.
        """
        from streaming_chain import GENESIS, _canonical_event_hash, iter_segment_events, segment_paths
        segment_events = []
        for path in segment_paths(self.ap.seg_dir):
            segment_events.append((path, [ev for ev, _s, _e in iter_segment_events(path)]))
        by_id = {ev.get("event_id"): ev for ev in current_base}
        for _path, events in segment_events:
            for ev in events:
                by_id[ev.get("event_id")] = ev
        previous = GENESIS
        for eid in sorted(by_id):
            event = by_id[eid]
            event["prev_hash"] = previous
            event["hash"] = _canonical_event_hash(event)
            previous = event["hash"]
        # This helper is used only for the legacy-decision-in-base case. Store the
        # re-chained history in chronological base order and leave segments empty so
        # the standard verifier can generate a genuine checkpoint/anchor.
        self._write_base([by_id[eid] for eid in sorted(by_id)])
        for path, _events in segment_events:
            path.write_text("")
        from streaming_chain import ChainVerifier
        verified = ChainVerifier(self.ap.base, self.ap.seg_dir, self.ap.ckpt).verify()
        assert verified.ok, verified.error

    def _drop_from_segments(self, pred):
        from streaming_chain import iter_segment_events, segment_paths
        for path in segment_paths(self.ap.seg_dir):
            keep = [ev for ev, _s, _e in iter_segment_events(path) if not pred(ev)]
            path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in keep))

    def _pull(self, wid, action="shell"):
        self.a.offer_work(wid, action=action)
        self.b.pull_peers()
        return _pull_only(self.b)

    def _outcomes(self, wid):
        return [e.payload["outcome"] for e in _results(self.b, wid)]

    def _fresh_b(self):
        from audited_decision import AuditedGearDecider
        fresh = LocalBody(root=self.b.root, body_id="body-b", peers=list(self.b.peers))
        fresh.bind_audit(AuditedGearDecider(self.dec.appender))
        fresh.loop.audit_results = self.b.loop.audit_results
        return fresh

    # --- legacy decision in the base blocks --------------------------------

    def test_legacy_decision_in_base_blocks_unconfirmable_no_second_decision(self):
        ap = self._bind("s40_legacy_base")
        self._pull("lb1")
        lid = self._legacy_decision()
        moved = self._move_to_base(lambda e: e.get("event_id") == lid)
        self.assertEqual([e["event_id"] for e in moved], [lid])
        self.assertFalse(any(e.get("event_id") == lid for e in _audit_events(ap)))
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        sig = _files_sig(ap)
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(rb["recovery"]["legacy_event_id"], lid)
        self.assertEqual(self._outcomes("lb1"), ["unconfirmable"])
        res = _results(self.b, "lb1")[0].payload
        self.assertIs(res["result_is_authorization"], False)
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)
        self.assertEqual(_files_sig(ap), sig)  # audit untouched, nothing created
        # once only, also with a fresh body object
        self._fresh_b().tick()
        self.assertEqual(self._outcomes("lb1"), ["unconfirmable"])

    def test_legacy_decision_in_base_without_timestamp_blocks(self):
        ap = self._bind("s40_legacy_base_nots")
        self._pull("lb2")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid, timestamp=None)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        self.assertEqual(self._outcomes("lb2"), ["unconfirmable"])
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_item_unknown_orphan_legacy_in_base_gets_item_unknown_not_decided(self):
        ap = self._bind("s40_iu_base")
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "iu1",
                                             "origin": "peer_work_intake",
                                             "from_peer": "body-a"})
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        self.assertEqual(self._outcomes("iu1"), ["item_unknown"])
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    # --- item_id lookups reach the base -------------------------------------

    def test_base_denial_with_item_id_recognized_as_decided(self):
        ap = self._bind("s40_itemid_deny", gear=2)
        item = self._pull("id1")
        out = self.b.loop._decide(item, 0)  # decided, then "killed" before work.result
        self.assertEqual(out["status"], "denied")
        aid = out["event_id"]
        self._move_to_base(lambda e: e.get("event_id") == aid)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual(self._outcomes("id1"), ["denied"])
        self.assertEqual(_results(self.b, "id1")[0].payload["decision_event_id"], aid)
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_base_grant_and_completion_with_item_id_recognized_done(self):
        ap = self._bind("s40_itemid_done", audit_results=True)
        item = self._pull("id2")
        self.b.loop._decide(item, 0)
        moved = self._move_to_base(lambda e: e.get("event_type") in (
            "AUTH_DECISION", "WORK_DONE", "POLL_OK"))
        self.assertEqual(sorted(e["event_type"] for e in moved),
                         ["AUTH_DECISION", "POLL_OK", "WORK_DONE"])
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual(self._outcomes("id2"), ["done"])
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_base_grant_with_item_id_without_completion_is_unrecorded(self):
        ap = self._bind("s40_itemid_unrec", audit_results=True)
        self._pull("id3")
        # A grant that was recorded without completion from the start. Do not write
        # followups and then delete them: the retained anchor must reject that history.
        self.dec.decide_from_chain(action="shell", body_id="body-b", item_id="id3")
        self._move_to_base(lambda e: e.get("event_type") == "AUTH_DECISION")
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        self.b.tick()
        self.assertEqual(self._outcomes("id3"), ["unrecorded"])
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    # --- base missing: normal behaviour ------------------------------------

    def test_base_missing_normal_behaviour_undecided_is_decided_once(self):
        ap = self._bind("s40_missing_undecided")
        self._pull("m1")
        ap.base.unlink()
        ap.ckpt.unlink()  # explicitly test the unanchored legacy behavior
        rb = self.b.tick()
        rec = rb["recovery"]
        self.assertEqual(rec["work_id"], "m1")
        self.assertNotIn("audit_lookup_failed", str(rec.get("reason")))
        # appender refuses to append without the base -> the decision is a recorded deny
        self.assertEqual(rec["mode"], "redecided")
        self.assertEqual(self._outcomes("m1"), ["denied"])
        self.b.tick()
        self.assertEqual(self._outcomes("m1"), ["denied"])

    def test_base_missing_segment_legacy_still_blocks(self):
        ap = self._bind("s40_missing_legacy")
        self._pull("m2")
        self._legacy_decision()
        ap.base.unlink()
        ap.ckpt.unlink()  # no retained anchor: preserve the no-base test scope
        self.b.tick()
        self.assertEqual(self._outcomes("m2"), ["unconfirmable"])

    # --- base unreadable / corrupt: skip, nothing written, retried later ----

    def _assert_skipped_then_recovers(self, wid, corrupt, restore, expect="unconfirmable"):
        ap = self.ap
        auth_n = _audit_count(ap, "AUTH_DECISION")
        corrupt()
        for _ in range(2):
            rb = self.b.tick()
            rec = rb["recovery"]
            self.assertEqual(rec["status"], "skipped", rec)
            self.assertTrue(str(rec["reason"]).startswith("audit_lookup_failed"), rec)
            self.assertIs(rb.get("fenced", False), False)
        self.assertEqual(self._outcomes(wid), [])
        self.assertEqual(_events(self.b.stream, "work.recovery.skipped"), [])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)
        restore()
        self._fresh_b().tick()
        self.assertEqual(self._outcomes(wid), [expect])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_base_truncated_skips_and_retries(self):
        ap = self._bind("s40_trunc")
        self._pull("c1")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid)
        good = ap.base.read_bytes()
        self._assert_skipped_then_recovers(
            "c1", lambda: ap.base.write_bytes(good[: len(good) // 2]),
            lambda: ap.base.write_bytes(good))

    def test_base_malformed_skips_and_retries(self):
        ap = self._bind("s40_malformed")
        self._pull("c2")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid)
        good = ap.base.read_bytes()
        self._assert_skipped_then_recovers(
            "c2", lambda: ap.base.write_bytes(b'{"events": [{"event_id": 1}, }'),
            lambda: ap.base.write_bytes(good))

    def test_base_without_events_array_skips(self):
        ap = self._bind("s40_noevents")
        self._pull("c3")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid)
        good = ap.base.read_bytes()
        self._assert_skipped_then_recovers(
            "c3", lambda: ap.base.write_text('{"current_gear": 3}'),
            lambda: ap.base.write_bytes(good))

    def test_base_permission_denied_skips_and_retries(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores file permissions")
        ap = self._bind("s40_perm")
        self._pull("c4")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid)
        self._assert_skipped_then_recovers(
            "c4", lambda: os.chmod(ap.base, 0),
            lambda: os.chmod(ap.base, 0o644))

    def test_base_dangling_symlink_is_unreadable_not_missing(self):
        ap = self._bind("s40_dangling")
        self._pull("c5")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid)
        good = ap.base.read_bytes()

        def corrupt():
            ap.base.unlink()
            ap.base.symlink_to(ap.base.parent / "does-not-exist.json")

        def restore():
            ap.base.unlink()
            ap.base.write_bytes(good)
        self._assert_skipped_then_recovers("c5", corrupt, restore)

    def test_item_unknown_orphan_base_corrupt_skips_without_result(self):
        ap = self._bind("s40_iu_corrupt")
        self.b.stream.append("work.pulled", {"body_id": "body-b", "work_id": "iu2",
                                             "origin": "peer_work_intake",
                                             "from_peer": "body-a"})
        good = ap.base.read_bytes()
        ap.base.write_bytes(good[:-5])
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertTrue(rb["recovery"]["reason"].startswith("audit_lookup_failed"))
        self.assertEqual(self._outcomes("iu2"), [])
        ap.base.write_bytes(good)
        self.b.tick()
        self.assertEqual(len(self._outcomes("iu2")), 1)
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_scan_itself_never_creates_base_or_lock(self):
        from audited_decision import find_item_records
        ap = self._bind("s40_nolock")
        lock = Path(str(ap.base) + ".lock")
        if lock.exists():
            lock.unlink()
        find_item_records(ap, body_id="body-b", item_id="nl1", legacy_scan=True)
        self.assertFalse(lock.exists())
        ap.base.unlink()
        ap.ckpt.unlink()  # unanchored missing-base read must still create nothing
        find_item_records(ap, body_id="body-b", item_id="nl1", legacy_scan=True)
        self.assertFalse(ap.base.exists())
        self.assertFalse(lock.exists())

    # --- duplicates across base and segments --------------------------------

    def test_duplicate_identical_events_across_base_and_segments_deduped(self):
        ap = self._bind("s40_dup_same")
        self._pull("d1")
        lid = self._legacy_decision()
        self._move_to_base(lambda e: e.get("event_id") == lid, timestamp="keep",
                           drop_from_segments=False)
        from audited_decision import find_item_records
        rec = find_item_records(ap, body_id="body-b", item_id="d1", legacy_scan=True,
                                legacy_action="shell", legacy_since_ts=None)
        self.assertEqual([e["event_id"] for e in rec["legacy_candidates"]], [lid])
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "unconfirmable")
        self.assertEqual(self._outcomes("d1"), ["unconfirmable"])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_duplicate_event_id_with_different_content_is_unknown(self):
        ap = self._bind("s40_dup_diff")
        self._pull("d2")
        lid = self._legacy_decision()
        base = _base_events(ap)
        seg_copy = [dict(e) for e in _audit_events(ap) if e.get("event_id") == lid][0]
        seg_copy["details"] = dict(seg_copy.get("details") or {}, action="other")
        self._write_base(base + [seg_copy])
        auth_n = _audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["status"], "skipped")
        self.assertIn("AuditBaseUnreadable", rb["recovery"]["reason"])
        self.assertEqual(self._outcomes("d2"), [])
        self.assertEqual(_audit_count(ap, "AUTH_DECISION"), auth_n)

    # --- linkage across base and segments -----------------------------------

    def test_legacy_in_base_proven_other_by_segment_followup_is_excluded(self):
        ap = self._bind("s40_link_other", audit_results=True)
        self._pull("k1")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "other-9")  # stays in the segment
        self._move_to_base(lambda e: e.get("event_id") == lid)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(rb["recovery"]["work_id"], "k1")
        self.assertEqual(len(self._outcomes("k1")), 1)
        self.assertNotIn("unconfirmable", self._outcomes("k1"))
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_legacy_in_base_proven_own_by_segment_followups_reports_done(self):
        ap = self._bind("s40_link_own", audit_results=True)
        self._pull("k2")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "k2")
        self._followup("POLL_OK", lid, "k2")
        self._move_to_base(lambda e: e.get("event_id") == lid)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "result_only")
        self.assertEqual(self._outcomes("k2"), ["done"])
        self.assertEqual(_results(self.b, "k2")[0].payload["decision_event_id"], lid)
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_legacy_in_segment_linked_by_followup_in_base(self):
        ap = self._bind("s40_link_fu_base", audit_results=True)
        self._pull("k3")
        lid = self._legacy_decision()
        wd = self._followup("WORK_DONE", lid, "other-3")
        self._move_to_base(lambda e: e.get("event_id") == wd)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(self._outcomes("k3")), 1)
        self.assertNotIn("unconfirmable", self._outcomes("k3"))
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)

    def test_legacy_followup_in_base_pointing_to_other_works_grant(self):
        # item-less WORK_DONE in the base, linked to a grant whose own WORK_DONE names
        # another work: excluded through the grant.
        ap = self._bind("s40_link_legfu", audit_results=True)
        self._pull("k4")
        lid = self._legacy_decision()
        self._followup("WORK_DONE", lid, "other-4")
        from audited_decision import record_followup
        auth = [e for e in _audit_events(ap, "AUTH_DECISION") if e["event_id"] == lid][0]
        r = record_followup(ap, "POLL_OK", {"body_id": "body-b", "action": "shell",
                                           "auth_event_id": lid, "auth_hash": auth["hash"]},
                            body_id="body-b")
        self.assertTrue(r.recorded)
        self._move_to_base(lambda e: e.get("event_id") == r.event_id)
        auth_n = _all_audit_count(ap, "AUTH_DECISION")
        rb = self.b.tick()
        self.assertEqual(rb["recovery"]["mode"], "redecided")
        self.assertEqual(len(self._outcomes("k4")), 1)
        self.assertNotIn("unconfirmable", self._outcomes("k4"))
        self.assertEqual(_all_audit_count(ap, "AUTH_DECISION"), auth_n)


if __name__ == "__main__":
    unittest.main()
