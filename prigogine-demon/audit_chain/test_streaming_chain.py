"""Streaming audit-chain verifier: checkpoint resume, broken tail, append-only."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from streaming_chain import ChainVerifier, _canonical_event_hash  # noqa: E402


def gen(out: Path, base=2000, seg=1000, segments=3, legacy_at=0):
    subprocess.run([sys.executable, str(HERE / "gen_chain.py"), "--out", str(out),
                    "--base-events", str(base), "--segment-events", str(seg),
                    "--segments", str(segments), "--legacy-at", str(legacy_at)],
                   check=True, capture_output=True)


def last_segment(root: Path) -> Path:
    return sorted((root / "audit-segments").glob("segment-*.jsonl"))[-1]


def append_event(root: Path, mutate=None) -> dict:
    seg = last_segment(root)
    lines = seg.read_bytes().splitlines()
    last = json.loads(lines[-1])
    e = {"event_id": last["event_id"] + 1, "timestamp": 1.0, "event_type": "TOOL_CALL",
         "actor": "runtime", "prev_hash": last["hash"], "details": {"n": 1}}
    e["hash"] = _canonical_event_hash(e)
    if mutate:
        mutate(e)
    with open(seg, "ab") as fh:
        fh.write((json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n").encode())
    return e


class ChainCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "chain"
        gen(self.root, legacy_at=1500)
        self.v = ChainVerifier(self.root / "events.json", self.root / "audit-segments",
                               self.root / "ckpt.json")

    def tearDown(self):
        self.tmp.cleanup()

    def snapshot(self) -> dict:
        out = {}
        for p in [self.root / "events.json", *sorted((self.root / "audit-segments").glob("*.jsonl"))]:
            out[p.name] = p.read_bytes()
        return out


class TestCheckpointResume(ChainCase):
    def test_first_run_then_resume_verifies_only_new_tail(self):
        r1 = self.v.verify()
        self.assertTrue(r1.ok)
        self.assertEqual(r1.total_verified, 3000)
        self.assertFalse(r1.started_from_checkpoint)
        for _ in range(5):
            append_event(self.root)
        v2 = ChainVerifier(self.root / "events.json", self.root / "audit-segments",
                           self.root / "ckpt.json")
        r2 = v2.verify()
        self.assertTrue(r2.ok)
        self.assertTrue(r2.started_from_checkpoint)
        self.assertEqual(r2.events_verified_this_run, 5)
        self.assertEqual(r2.total_verified, 3005)

    def test_legacy_termination_exemption_preserved(self):
        r = self.v.verify()
        self.assertTrue(r.ok)
        self.assertEqual(r.legacy_exemptions, [1500])


class TestBrokenTail(ChainCase):
    def test_broken_self_hash_in_new_tail_detected(self):
        self.assertTrue(self.v.verify().ok)
        append_event(self.root)
        def bad(e):
            e["details"] = {"tampered": True}  # hash no longer matches content
        append_event(self.root, mutate=bad)
        r = self.v.verify()
        self.assertFalse(r.ok)
        self.assertEqual(r.error["kind"], "self_hash_mismatch")
        self.assertEqual(r.error["event_id"], 3002)

    def test_broken_prev_hash_link_detected(self):
        self.assertTrue(self.v.verify().ok)
        def bad(e):
            e["prev_hash"] = "f" * 64
            e["hash"] = _canonical_event_hash(e)
        append_event(self.root, mutate=bad)
        r = self.v.verify()
        self.assertFalse(r.ok)
        self.assertEqual(r.error["kind"], "prev_hash_mismatch")

    def test_failed_checkpoint_not_trusted_next_run(self):
        self.v.verify()
        def bad(e):
            e["details"] = {"tampered": True}
        append_event(self.root, mutate=bad)
        self.assertFalse(self.v.verify().ok)
        r = self.v.verify()
        self.assertFalse(r.ok)
        self.assertFalse(r.started_from_checkpoint)
        self.assertEqual(r.checkpoint_reset, "previous_run_failed")


class TestAppendOnly(ChainCase):
    def test_verifier_does_not_modify_chain_files(self):
        before = self.snapshot()
        self.v.verify()
        append_event(self.root)
        mid = self.snapshot()
        self.v.verify()
        after = self.snapshot()
        self.assertEqual(before[ "events.json"], mid["events.json"])
        for k in mid:
            self.assertTrue(after[k].startswith(mid[k]) if k != "events.json" else after[k] == mid[k])
        self.assertEqual(mid, after)

    def test_truncation_detected_and_rescans(self):
        self.v.verify()
        seg = last_segment(self.root)
        data = seg.read_bytes().splitlines(keepends=True)
        with open(seg, "wb") as fh:
            fh.writelines(data[:-3])
        r = self.v.verify()
        self.assertFalse(r.started_from_checkpoint)
        self.assertTrue(str(r.checkpoint_reset).startswith("file_shrank"))

    def test_rewrite_in_place_detected(self):
        self.v.verify()
        base = self.root / "events.json"
        b = bytearray(base.read_bytes())
        i = b.find(b'"actor": "runtime"')
        b[i + len('"actor": "'):i + len('"actor": "') + 7] = b"Runtime"
        with open(base, "r+b") as fh:
            fh.seek(0)
            fh.write(bytes(b))
        r = self.v.verify()
        self.assertFalse(r.started_from_checkpoint)


if __name__ == "__main__":
    unittest.main()


class TestBlockFingerprint(unittest.TestCase):
    """Fixed-size block hashes over the verified prefix."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.template = Path(cls.tmp.name) / "template"
        gen(cls.template, base=60000, seg=20000, segments=4, legacy_at=38166)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fresh(self, name: str) -> Path:
        root = Path(self.tmp.name) / name
        shutil.copytree(self.template, root)
        return root

    @staticmethod
    def rewrite_middle_same_size(path: Path, needle=b'"actor": "runtime"', repl=b'"actor": "Runtime"'):
        b = bytearray(path.read_bytes())
        size = len(b)
        mid = size // 2
        i = b.find(needle, mid)
        if i < 0:
            i = b.rfind(needle, 0, mid)
        assert i >= 0 and len(needle) == len(repl)
        b[i:i + len(needle)] = repl
        with open(path, "r+b") as fh:
            fh.seek(0)
            fh.write(bytes(b))
        assert path.stat().st_size == size
        return i, size

    def test_middle_rewrite_same_size_edges_misses_blocks_detect(self):
        results = {}
        for scheme in ("edges", "blocks"):
            root = self.fresh(f"mid-{scheme}")
            v = ChainVerifier(root / "events.json", root / "audit-segments", root / "ckpt.json",
                              fingerprint=scheme)
            self.assertTrue(v.verify().ok)
            pos, size = self.rewrite_middle_same_size(root / "events.json")
            r = v.verify()
            results[scheme] = (r.started_from_checkpoint, r.checkpoint_reset, r.ok)
        # old edges fingerprint: checkpoint still trusted (the gap)
        self.assertTrue(results["edges"][0], results)
        # block hashes: checkpoint invalidated and full streaming re-verify finds the tamper
        self.assertFalse(results["blocks"][0], results)
        self.assertTrue(str(results["blocks"][1]).startswith("prefix_changed"), results)
        self.assertFalse(results["blocks"][2], results)

    def test_middle_rewrite_in_segment_detected(self):
        root = self.fresh("mid-seg")
        v = ChainVerifier(root / "events.json", root / "audit-segments", root / "ckpt.json")
        self.assertTrue(v.verify().ok)
        seg = sorted((root / "audit-segments").glob("segment-*.jsonl"))[1]
        self.rewrite_middle_same_size(seg)
        r = v.verify()
        self.assertFalse(r.started_from_checkpoint)
        self.assertTrue(str(r.checkpoint_reset).startswith("prefix_changed"))
        self.assertFalse(r.ok)

    def test_append_only_new_events_resume_from_checkpoint(self):
        root = self.fresh("append")
        v = ChainVerifier(root / "events.json", root / "audit-segments", root / "ckpt.json")
        r1 = v.verify()
        self.assertTrue(r1.ok)
        for _ in range(7):
            append_event(root)
        r2 = ChainVerifier(root / "events.json", root / "audit-segments", root / "ckpt.json").verify()
        self.assertTrue(r2.started_from_checkpoint)
        self.assertEqual(r2.events_verified_this_run, 7)
        self.assertTrue(r2.ok)
        self.assertEqual(r2.legacy_exemptions, [38166])

    def test_old_scheme_checkpoint_not_trusted(self):
        root = self.fresh("scheme")
        ChainVerifier(root / "events.json", root / "audit-segments", root / "ckpt.json",
                      fingerprint="edges").verify()
        r = ChainVerifier(root / "events.json", root / "audit-segments", root / "ckpt.json").verify()
        self.assertFalse(r.started_from_checkpoint)
        self.assertTrue(str(r.checkpoint_reset).startswith("fingerprint_scheme_changed"))
        self.assertTrue(r.ok)


class TestBlockFingerprintMemory(unittest.TestCase):
    def test_block_hashing_memory_bounded_by_block_size(self):
        import tracemalloc
        from streaming_chain import _block_hashes
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "c"
            gen(root, base=120000, seg=40000, segments=4)
            base = root / "events.json"
            size = base.stat().st_size
            self.assertGreater(size, 40 << 20)
            peaks = {}
            for bs in (1 << 20, 4 << 20):
                tracemalloc.start()
                hs = _block_hashes(base, size, bs)
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                peaks[bs] = peak
                self.assertEqual(len(hs), -(-size // bs))
            for bs, peak in peaks.items():
                self.assertLess(peak, 3 * bs + (4 << 20), (bs, peak))
            print(f"\nbase_bytes={size} block_hash_peak_traced={peaks}")
