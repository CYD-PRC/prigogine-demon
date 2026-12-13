"""Slice 12 tests: MMR prefix fingerprint."""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import merkle_prefix as mp  # noqa: E402
from test_incremental_append import make_chain, chain_bytes  # noqa: E402
from incremental_append import IncrementalAppender, ChainIntegrityError  # noqa: E402
from streaming_chain import ChainVerifier  # noqa: E402


def rewrite_in_place(path: Path, pos: int, old: bytes, new: bytes):
    ino_before = path.stat().st_ino
    size_before = path.stat().st_size
    with open(path, "r+b") as fh:
        fh.seek(pos)
        cur = fh.read(len(old))
        assert cur == old, (cur, old)
        fh.seek(pos)
        fh.write(new)
    assert path.stat().st_ino == ino_before and path.stat().st_size == size_before


class MMRUnitTests(unittest.TestCase):
    def test_extend_equals_full_build(self):
        p = Path("/tmp/mmr_unit.bin")
        p.write_bytes(os.urandom(5_000_000))
        a = mp.build_mmr(p, 1_500_000, 1 << 20)
        for upto in (2_000_000, 3_145_728, 4_000_000, 5_000_000):
            a = mp.extend_mmr(p, a, upto)
            self.assertEqual(a, mp.build_mmr(p, upto, 1 << 20), upto)

    def test_verify_detects_middle_and_fails_closed_on_error(self):
        p = Path("/tmp/mmr_unit2.bin")
        p.write_bytes(b"a" * 3_000_000)
        m = mp.build_mmr(p, 3_000_000, 1 << 20)
        self.assertEqual(mp.verify_mmr(p, m), (True, "ok"))
        rewrite_in_place(p, 1_500_000, b"a", b"b")
        self.assertEqual(mp.verify_mmr(p, m), (False, "prefix_changed"))
        ok, why = mp.verify_mmr(Path("/tmp/does_not_exist_mmr"), m)
        self.assertFalse(ok)
        self.assertTrue(why.startswith("check_failed"))


class AppendMMRTests(unittest.TestCase):
    def _chain(self, name):
        d, a = make_chain(name)
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json", with_mmr=True).verify()
        assert v.ok
        return d

    def test_middle_rewrite_detected_at_append_with_mmr(self):
        d = self._chain("s12_middle")
        seg = sorted((d / "audit-segments").glob("segment-*.jsonl"))[0]
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        rewrite_in_place(seg, pos, b'"actor": "runtime"', b'"actor": "runtimX"')
        before = chain_bytes(d)
        default = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json")
        mmr = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", prefix_check="mmr")
        with self.assertRaises(ChainIntegrityError):
            mmr.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)
        r = default.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")  # known limit of default
        self.assertEqual(r.event["event_id"], 61)

    def test_base_middle_rewrite_detected(self):
        d = self._chain("s12_basemiddle")
        base = d / "events.json"
        data = base.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        rewrite_in_place(base, pos, b'"actor": "runtime"', b'"actor": "runtimX"')
        mmr = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", prefix_check="mmr")
        with self.assertRaises(ChainIntegrityError):
            mmr.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")

    def test_append_growth_extends_mmr_cheaply_and_checkpoint_small(self):
        d = self._chain("s12_grow")
        a = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", prefix_check="none")
        for i in range(5):
            a.append({"event_type": "TOOL_CALL", "n": i}, memory_gear_source="api")
        c = json.loads((d / "ck.json").read_text())
        for name, m in c["files"].items():
            self.assertIn("mmr", m, name)
            path = d / "events.json" if name == "base" else d / "audit-segments" / name
            upto = int(m["mmr"]["full_blocks"]) * m["mmr"]["block_size"] + int(m["mmr"]["tail_len"])
            self.assertEqual(upto, int(m["offset"]))
            self.assertEqual(m["mmr"], mp.build_mmr(path, upto, m["mmr"]["block_size"]))
        mmr = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", prefix_check="mmr")
        r = mmr.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(r.event["event_id"], 66)

    def test_missing_mmr_fails_closed(self):
        d, a = make_chain("s12_nommr")  # verifier without with_mmr -> no mmr in checkpoint
        mmr = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", prefix_check="mmr")
        before = chain_bytes(d)
        with self.assertRaises(ChainIntegrityError):
            mmr.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(chain_bytes(d), before)

    def test_legacy_exemption_preserved(self):
        d, a = make_chain("s12_legacy", legacy_at=30)
        v = ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json", with_mmr=True).verify()
        self.assertTrue(v.ok)
        self.assertIn(30, v.legacy_exemptions)
        mmr = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json", prefix_check="mmr")
        r = mmr.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        self.assertEqual(r.event["event_id"], 61)

    def test_new_segment_gets_mmr(self):
        d, a = make_chain("s12_roll", segment_max=1)
        ChainVerifier(d / "events.json", d / "audit-segments", d / "ck.json", with_mmr=True).verify()
        m = IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json",
                                prefix_check="mmr", segment_max_bytes=1)
        for i in range(3):
            r = m.append({"event_type": "TOOL_CALL"}, memory_gear_source="api")
        c = json.loads((d / "ck.json").read_text())
        self.assertTrue(all("mmr" in f for f in c["files"].values()))
        self.assertGreaterEqual(len(c["files"]), 5)

    def test_decision_with_mmr_denies_on_middle_rewrite(self):
        from audited_decision import AuditedGearDecider
        d = self._chain("s12_decision")
        seg = sorted((d / "audit-segments").glob("segment-*.jsonl"))[0]
        data = seg.read_bytes()
        pos = data.find(b'"actor": "runtime"', len(data) // 2)
        rewrite_in_place(seg, pos, b'"actor": "runtime"', b'"actor": "runtimX"')
        st = d / "audit-segments" / "state.json"
        s = json.loads(st.read_text()); s["current_gear"] = 3; st.write_text(json.dumps(s))
        dec = AuditedGearDecider(IncrementalAppender(d / "events.json", d / "audit-segments", d / "ck.json",
                                                     prefix_check="mmr"))
        r = dec.decide_from_chain(action="observe")
        self.assertFalse(r.allowed)
        self.assertTrue(r.reason.startswith("audit_append_failed:ChainIntegrityError"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
