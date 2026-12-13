"""Tests for incremental_append.py (prototype, box only)."""
import json
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from streaming_chain import ChainVerifier, _canonical_event_hash  # noqa: E402
import incremental_append as ia  # noqa: E402
from incremental_append import (  # noqa: E402
    IncrementalAppender, ChainAnchorError, ChainIntegrityError, ChainRaceError,
    ChainTruncatedError,
)

TMP = HERE / "tests_append" / "_t"
STATE = {"current_gear": 3, "control_entropy": 0.0, "last_activity_time": 0.0,
         "autogpt_sc": 0, "autogpt_event_count": 0, "autogpt_tool_calls": 0,
         "gear_source": "api"}


def make_chain(name, base=40, segs=20, nseg=2, legacy_at=0, segment_max=None):
    d = TMP / name
    if d.exists():
        shutil.rmtree(d)
    subprocess.run([sys.executable, str(HERE / "gen_chain.py"), "--out", str(d),
                    "--base-events", str(base), "--segment-events", str(segs),
                    "--segments", str(nseg), "--legacy-at", str(legacy_at)],
                   check=True, capture_output=True)
    v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
    assert v.ok, v.error
    # slice 11: top-level current_gear mirrors the chain-derived gear, as A keeps them in sync
    st = dict(STATE)
    st["current_gear"] = v.derived_gear if v.derived_gear is not None else STATE["current_gear"]
    (d / "audit-segments" / "state.json").write_text(json.dumps(st))
    kw = {"segment_max_bytes": segment_max} if segment_max else {}
    return d, IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", **kw)


def all_events(d):
    out = []
    from streaming_chain import iter_base_events, iter_segment_events, segment_paths
    out += [e for e, _, _ in iter_base_events(d / "events.json")]
    for p in segment_paths(d / "audit-segments"):
        out += [e for e, _, _ in iter_segment_events(p)]
    return out


def chain_bytes(d):
    b = {p.name: p.read_bytes() for p in [d / "events.json"] + sorted((d / "audit-segments").glob("segment-*.jsonl"))}
    return b


def assert_prefix_preserved(tc, before, after):
    for name, old in before.items():
        tc.assertIn(name, after)
        tc.assertEqual(after[name][:len(old)], old, f"prefix rewritten in {name}")


def ck(d):
    return json.loads((d / "ck.json").read_text())


class IncrementalAppendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)

    def test_append_extends_chain_and_checkpoint(self):
        d, a = make_chain("extend")
        before_ck = ck(d)
        before = chain_bytes(d)
        reads = []
        orig = ia.read_tail_segment_event
        ia.read_tail_segment_event = lambda p, m=8 << 20: (lambda r: reads.append(r[1]) or r)(orig(p, m))
        try:
            results = [a.append({"event_type": "TOOL_CALL", "actor": "t", "n": i},
                                memory_gear_source="api") for i in range(5)]
        finally:
            ia.read_tail_segment_event = orig
        after_ck = ck(d)
        self.assertEqual(after_ck["total_verified"], before_ck["total_verified"] + 5)
        self.assertEqual(after_ck["prev_hash"], results[-1].event["hash"])
        ids = [r.event["event_id"] for r in results]
        self.assertEqual(ids, list(range(61, 66)))
        evs = all_events(d)
        self.assertEqual(len(evs), 65)
        for prev, cur in zip(evs, evs[1:]):
            self.assertEqual(cur["prev_hash"], prev["hash"])
            self.assertEqual(cur["hash"], _canonical_event_hash(cur))
        assert_prefix_preserved(self, before, chain_bytes(d))
        # checkpoint written by append is accepted by the streaming verifier as-is
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok, v.error)
        self.assertTrue(v.started_from_checkpoint)
        self.assertIsNone(v.checkpoint_reset)
        self.assertEqual(v.events_verified_this_run, 0)
        self.assertEqual(v.total_verified, 65)
        # tail read bounded (64 KiB chunk + 1)
        self.assertTrue(all(r <= 65537 for r in reads), reads)

    def test_segment_rollover_creates_new_segment_exclusively(self):
        d, a = make_chain("roll", segment_max=1)
        n_before = len(list((d / "audit-segments").glob("segment-*.jsonl")))
        before = chain_bytes(d)
        r = a.append({"event_type": "TOOL_CALL", "actor": "t"}, memory_gear_source="api")
        n_after = len(list((d / "audit-segments").glob("segment-*.jsonl")))
        self.assertEqual(n_after, n_before + 1)
        self.assertEqual(r.segment, f"segment-{n_after:06d}.jsonl")
        assert_prefix_preserved(self, before, chain_bytes(d))
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint and v.events_verified_this_run == 0)

    def test_unverifiable_tail_refuses(self):
        # (a) tampered tail event content (self-hash mismatch)
        d, a = make_chain("tamper")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        data = last.read_bytes()
        pos = data.rfind(b'"actor": "runtime"')
        self.assertGreater(pos, 0)
        with open(last, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "runtimX"')
        before = chain_bytes(d)
        ck_before = (d / "ck.json").read_bytes()
        with self.assertRaises(ChainAnchorError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)
        self.assertEqual((d / "ck.json").read_bytes(), ck_before)

    def test_tail_replaced_by_valid_other_event_refuses(self):
        # tail self-hash ok but not the checkpoint tail -> suffix verify must refuse
        d, a = make_chain("swap")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        lines = last.read_bytes().splitlines(keepends=True)
        forged = json.loads(lines[-1])
        forged["actor"] = "forged"
        forged["hash"] = _canonical_event_hash(forged)
        lines[-1] = (json.dumps(forged, ensure_ascii=False, sort_keys=True) + "\n").encode()
        last.write_bytes(b"".join(lines))
        before = chain_bytes(d)
        with self.assertRaises(ia.AuditAppendError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)

    def test_tail_replaced_same_length_refuses(self):
        d, a = make_chain("swapsame")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        lines = last.read_bytes().splitlines(keepends=True)
        forged = json.loads(lines[-1])
        forged["actor"] = "runtimX"  # same length as "runtime"
        forged["hash"] = _canonical_event_hash(forged)
        lines[-1] = (json.dumps(forged, ensure_ascii=False, sort_keys=True) + "\n").encode()
        last.write_bytes(b"".join(lines))
        before = chain_bytes(d)
        with self.assertRaises(ChainAnchorError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)

    def test_middle_rewrite_default_not_checked_optional_checked(self):
        # Known limit: default append path reads only the tail, so an in-place middle
        # rewrite (same inode/size) is not seen. Opt-in recheck_prefix_blocks catches it.
        d, a = make_chain("middle")
        seg = sorted((d / "audit-segments").glob("segment-*.jsonl"))[0]
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        with open(seg, "r+b") as fh:
            fh.seek(pos)
            fh.write(b'"actor": "runtimX"')
        b = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json",
                                recheck_prefix_blocks=True)
        before = chain_bytes(d)
        with self.assertRaises(ChainIntegrityError):
            b.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)
        r = a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")  # default: proceeds
        self.assertEqual(r.event["event_id"], 61)
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertFalse(v.started_from_checkpoint)  # verifier still detects on resume
        self.assertEqual(v.checkpoint_reset, f"prefix_changed:{seg.name}")

    def test_other_writer_appended_valid_suffix_is_adopted(self):
        d, a = make_chain("suffix")
        # simulate a crash of ourselves after write: append, then roll checkpoint back
        old_ck = (d / "ck.json").read_bytes()
        a.append({"event_type": "TOOL_CALL", "n": "other"}, memory_gear_source="api")
        (d / "ck.json").write_bytes(old_ck)
        r = a.append({"event_type": "TOOL_CALL", "n": "mine"}, memory_gear_source="api")
        self.assertEqual(r.event["event_id"], 62)
        evs = all_events(d)
        self.assertEqual(evs[-1]["prev_hash"], evs[-2]["hash"])
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint and v.events_verified_this_run == 0)

    def test_invalid_checkpoint_refuses(self):
        d, a = make_chain("nock")
        before = chain_bytes(d)
        (d / "ck.json").write_text("{bad")
        with self.assertRaises(ChainIntegrityError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        c = ck(d) if False else None
        self.assertEqual(chain_bytes(d), before)

    def test_failed_verification_checkpoint_refuses(self):
        d, a = make_chain("failedck")
        c = ck(d)
        c["verified_ok"] = False
        (d / "ck.json").write_text(json.dumps(c))
        before = chain_bytes(d)
        with self.assertRaises(ChainIntegrityError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)

    def test_torn_tail_refuses(self):
        d, a = make_chain("torn")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        with open(last, "ab") as fh:
            fh.write(b'{"event_id": 61, "partial"')
        before = chain_bytes(d)
        with self.assertRaises(ChainAnchorError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)

    def test_gear_source_gate(self):
        d, a = make_chain("gear")
        before = chain_bytes(d)
        with self.assertRaises(ChainIntegrityError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="auto")
        with self.assertRaises(ChainIntegrityError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api", state_restored=False)
        self.assertEqual(chain_bytes(d), before)
        r = a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(r.event["event_id"], 61)

    def test_top_key_gate(self):
        d, a = make_chain("topkey")
        st = dict(STATE)
        st.pop("control_entropy")
        (d / "audit-segments" / "state.json").write_text(json.dumps(st))
        before = chain_bytes(d)
        with self.assertRaises(ChainIntegrityError) as cm:
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertIn("control_entropy", str(cm.exception))
        self.assertEqual(chain_bytes(d), before)

    def test_race_guard_out_of_lock_writer(self):
        d, a = make_chain("race")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]

        def hook():
            with open(last, "ab") as fh:
                fh.write(b"\n")  # out-of-lock writer changes size/mtime
        before = chain_bytes(d)
        with self.assertRaises(ChainRaceError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api",
                     _test_hook_before_write=hook)
        self.assertEqual(last.read_bytes(), before[last.name] + b"\n")

    def test_shrink_or_inode_change_refuses(self):
        d, a = make_chain("shrink")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        data = last.read_bytes()
        cut = data.rfind(b"\n", 0, len(data) - 1) + 1
        last.write_bytes(data[:cut])
        with self.assertRaises(ChainTruncatedError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        d, a = make_chain("inode")
        last = sorted((d / "audit-segments").glob("segment-*.jsonl"))[-1]
        tmp = last.with_suffix(".copy")
        tmp.write_bytes(last.read_bytes())
        os.replace(tmp, last)
        with self.assertRaises(ChainIntegrityError):
            a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")

    def test_legacy_termination_tail_exempt(self):
        d, a = make_chain("legacy", legacy_at=60)
        r = a.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        evs = all_events(d)
        self.assertEqual(r.event["prev_hash"], evs[-2]["hash"])
        self.assertEqual(r.event["event_id"], 61)
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok, v.error)
        self.assertIn(60, v.legacy_exemptions)

    def test_crash_between_write_and_checkpoint_recovers(self):
        d, a = make_chain("crash")
        orig = a._checkpoint_after_append

        def boom(*args):
            raise OSError("simulated crash before checkpoint save")
        a._checkpoint_after_append = boom
        with self.assertRaises(OSError):
            a.append({"event_type": "TOOL_CALL", "n": 1}, memory_gear_source="api")
        a._checkpoint_after_append = orig
        r = a.append({"event_type": "TOOL_CALL", "n": 2}, memory_gear_source="api")
        self.assertEqual(r.event["event_id"], 62)
        evs = all_events(d)
        self.assertEqual([e["event_id"] for e in evs[-2:]], [61, 62])
        self.assertEqual(evs[-1]["prev_hash"], evs[-2]["hash"])
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok and v.started_from_checkpoint and v.total_verified == 62)

    def test_append_only_bytes_only_grow(self):
        d, a = make_chain("grow")
        prev = chain_bytes(d)
        sizes = [sum(len(v) for v in prev.values())]
        for i in range(6):
            a.append({"event_type": "TOOL_CALL", "n": i}, memory_gear_source="api")
            cur = chain_bytes(d)
            assert_prefix_preserved(self, prev, cur)
            sizes.append(sum(len(v) for v in cur.values()))
            prev = cur
        self.assertEqual(sizes, sorted(sizes))
        self.assertTrue(all(b > a_ for a_, b in zip(sizes, sizes[1:])))
        base_before = prev["events.json"]
        self.assertEqual((d / "events.json").read_bytes(), base_before)


def _worker(args):
    d, n, wid = args
    a = IncrementalAppender(Path(d) / "events.json", Path(d) / "audit-segments", Path(d) / "ck.json")
    ok, refused = 0, 0
    for i in range(n):
        try:
            a.append({"event_type": "TOOL_CALL", "actor": f"w{wid}", "n": i}, memory_gear_source="api")
            ok += 1
        except ia.AuditAppendError:
            refused += 1
    return ok, refused


class ConcurrentAppendTests(unittest.TestCase):
    def test_concurrent_append_does_not_fork_or_rewrite(self):
        d, a = make_chain("concurrent")
        before = chain_bytes(d)
        procs, per = 4, 25
        with mp.get_context("fork").Pool(procs) as pool:
            res = pool.map(_worker, [(str(d), per, w) for w in range(procs)])
        ok = sum(r[0] for r in res)
        refused = sum(r[1] for r in res)
        self.assertEqual(ok, procs * per, res)
        self.assertEqual(refused, 0)
        after = chain_bytes(d)
        assert_prefix_preserved(self, before, after)
        evs = all_events(d)
        self.assertEqual(len(evs), 60 + procs * per)
        ids = [e["event_id"] for e in evs]
        self.assertEqual(ids, list(range(1, len(evs) + 1)))  # no duplicates / forks
        for prev, cur in zip(evs, evs[1:]):
            self.assertEqual(cur["prev_hash"], prev["hash"])  # single linear chain
            self.assertEqual(cur["hash"], _canonical_event_hash(cur))
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json").verify()
        self.assertTrue(v.ok, v.error)
        self.assertTrue(v.started_from_checkpoint)
        self.assertEqual(v.events_verified_this_run, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
