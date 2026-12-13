"""Slice 8 tests: gear decision + incremental audit append (box only)."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_incremental_append import make_chain, all_events, chain_bytes, assert_prefix_preserved  # noqa: E402
from audited_decision import AuditedGearDecider  # noqa: E402
from streaming_chain import ChainVerifier  # noqa: E402

TMP = HERE / "tests_append" / "_t8"


def setup(name):
    d, a = make_chain(name)
    return d, a, AuditedGearDecider(a)


def last_details(d):
    return all_events(d)[-1]


def server_set_gear(d, a, g):
    """Slice 26: only the server writer role sets the authoritative gear (chain
    GEAR_SWITCH + top-level current_gear). The caller-supplied server_gear of decide()
    is a claim and no longer authorizes."""
    from incremental_append import IncrementalAppender
    srv = IncrementalAppender(a.base, a.seg_dir, a.ckpt, writer_role="server")
    srv.append({"event_type": "GEAR_SWITCH", "new_gear": g, "actor": "server"},
               memory_gear_source="api")
    srv.set_top_level_current_gear(g)


class AuditedDecisionTests(unittest.TestCase):
    def test_allow_is_audited(self):
        d, a, dec = setup("s8_allow")
        server_set_gear(d, a, 3)  # slice 26: authority comes from the server, not the caller
        before = chain_bytes(d)
        r = dec.decide(server_gear=3, action="adapt")
        self.assertTrue(r.allowed)
        self.assertTrue(r.audit_recorded)
        ev = last_details(d)
        self.assertEqual(ev["event_type"], "AUTH_DECISION")
        self.assertEqual(ev["event_id"], r.audit_event_id)
        self.assertTrue(ev["details"]["policy_allowed"])
        self.assertEqual(ev["details"]["server_gear"], 3)
        assert_prefix_preserved(self, before, chain_bytes(d))
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint and v.events_verified_this_run == 0)

    def test_deny_is_audited(self):
        d, a, dec = setup("s8_deny")
        r = dec.decide(server_gear=2, action="shell")
        self.assertFalse(r.allowed)
        self.assertEqual(r.reason, "server_gear_below_required")
        self.assertTrue(r.audit_recorded)
        self.assertFalse(last_details(d)["details"]["policy_allowed"])

    def test_unknown_gear_denies(self):
        # slice 26: unknown means the *cross-checked* gear is unknown. The caller value is
        # a recorded claim; an invalid caller value neither authorizes nor denies.
        d, a, dec = setup("s8_unknown")
        c = json.loads((d / "ck.json").read_text())
        c["gear_status"] = "unknown"
        c["derived_gear"] = None
        (d / "ck.json").write_text(json.dumps(c))
        for g in (None, "LET_GO", 4.5, True, 0, 6, "x"):
            r = dec.decide(server_gear=g, action="observe", claimed_gear=4)
            self.assertFalse(r.allowed, g)
            self.assertEqual(r.reason, "unknown_or_missing_server_gear")
            self.assertIsNone(r.server_gear)
            self.assertTrue(r.audit_recorded)
        evs = all_events(d)[-7:]
        self.assertTrue(all(e["event_type"] == "AUTH_DECISION" for e in evs))
        self.assertEqual([e["details"]["caller_server_gear_raw"] for e in evs],
                         [None, "LET_GO", 4.5, True, 0, 6, "x"])
        self.assertTrue(all(e["details"]["caller_server_gear_is_claim"] for e in evs))

    def test_claimed_gear_recorded_but_ignored(self):
        d, a, dec = setup("s8_claimed")
        r = dec.decide(server_gear=1, action="shell", claimed_gear=4)
        self.assertFalse(r.allowed)
        det = last_details(d)["details"]
        self.assertEqual(det["claimed_gear"], 4)
        # slice 26: caller server_gear=1 is a claim; the recorded server gear is the
        # cross-checked chain gear (2), and the caller's 1 is recorded separately.
        self.assertEqual(det["server_gear"], 2)
        self.assertEqual(det["caller_server_gear_raw"], 1)
        self.assertTrue(det["caller_server_gear_is_claim"])
        r2 = dec.decide(server_gear=None, action="observe", claimed_gear="4")
        # slice 26: caller server_gear=None is a claim; cross-checked gear 2 allows observe
        self.assertTrue(r2.allowed)
        det2 = last_details(d)["details"]
        self.assertEqual(det2["claimed_gear_raw"], "4")
        self.assertEqual(det2["server_gear"], 2)
        self.assertIsNone(det2["caller_server_gear_raw"])

    def test_append_failure_denies_even_if_policy_allows(self):
        d, a, dec = setup("s8_fail")
        # (a) failure after the segment write, before the checkpoint save:
        #     the event is on disk (append-only, never rolled back) but the decision denies.
        orig = a._checkpoint_after_append

        def boom(*args, **kw):
            raise OSError("checkpoint save failed")
        server_set_gear(d, a, 4)  # slice 26: policy allows only via the server gear
        n0 = len(all_events(d))
        a._checkpoint_after_append = boom
        r = dec.decide(server_gear=4, action="shell")
        a._checkpoint_after_append = orig
        self.assertTrue(r.policy_allowed)
        self.assertFalse(r.allowed)
        self.assertFalse(r.audit_recorded)
        self.assertTrue(r.reason.startswith("audit_append_failed:"))
        self.assertEqual(len(all_events(d)), n0 + 1)
        # next decision: suffix (the un-checkpointed event) is verified and adopted
        r2 = dec.decide(server_gear=4, action="shell")
        self.assertTrue(r2.allowed and r2.audit_recorded)
        self.assertEqual(r2.audit_event_id, n0 + 2)

        # (b) failure before write (lock file path unusable) -> deny, nothing written
        before = chain_bytes(d)
        saved = a.lock_path
        a.lock_path = d / "no_such_dir" / "x.lock"
        r3 = dec.decide(server_gear=4, action="shell")
        a.lock_path = saved
        # slice 26: the cross-check runs inside the append lock; if the append fails before
        # it, no policy result exists and the reported policy is the fail-closed unknown.
        self.assertFalse(r3.allowed)
        self.assertEqual(chain_bytes(d), before)

    def test_unverifiable_tail_denies(self):
        d, a, dec = setup("s8_tail")
        server_set_gear(d, a, 4)  # slice 26
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        data = last.read_bytes()
        # slice 26: the tail line is the server GEAR_SWITCH; corrupt a byte inside it
        tail_start = data.rstrip(bytes([10])).rfind(bytes([10])) + 1
        pos = data.rfind(b'"actor": "server"')
        self.assertGreaterEqual(pos, tail_start)
        with open(last, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "servrX"')
        before = chain_bytes(d)
        r = dec.decide(server_gear=4, action="shell")
        # slice 26: unverifiable tail -> append refused before the in-lock cross-check,
        # so the reported policy is the fail-closed unknown; the decision denies.
        self.assertFalse(r.policy_allowed)
        self.assertFalse(r.allowed)
        self.assertFalse(r.audit_recorded)
        self.assertIn("ChainAnchorError", r.reason)
        self.assertEqual(chain_bytes(d), before)

    def test_failed_checkpoint_denies(self):
        d, a, dec = setup("s8_ck")
        server_set_gear(d, a, 5)  # slice 26
        c = json.loads((d / "ck.json").read_text())
        c["verified_ok"] = False
        (d / "ck.json").write_text(json.dumps(c))
        r = dec.decide(server_gear=5, action="shell")
        # slice 26: failed checkpoint -> cross-check cannot run -> policy unknown, deny
        self.assertFalse(r.policy_allowed)
        self.assertFalse(r.allowed)
        self.assertFalse(r.audit_recorded)

    def test_one_event_per_decision(self):
        d, a, dec = setup("s8_count")
        n0 = len(all_events(d))
        for i in range(5):
            dec.decide(server_gear=3, action="observe", claimed_gear=i)
        evs = all_events(d)
        self.assertEqual(len(evs), n0 + 5)
        self.assertEqual([e["details"]["claimed_gear_raw"] for e in evs[-5:]], [0, 1, 2, 3, 4])


if __name__ == "__main__":
    unittest.main(verbosity=2)
