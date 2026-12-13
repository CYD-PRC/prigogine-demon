"""Append-only segmented stream + streaming / bounded-memory reads."""

from __future__ import annotations

import json
import tempfile
import tracemalloc
import unittest
from pathlib import Path

from prigogine.event_stream import AppendOnlyError, EventStream


class TestEventStream(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stream = EventStream(self.root, segment_max_bytes=512)

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_and_iter(self):
        e1 = self.stream.append("a", {"n": 1})
        e2 = self.stream.append("b", {"n": 2})
        events = [e for e, _, _ in self.stream.iter_events()]
        self.assertEqual([e.event_id for e in events], [e1.event_id, e2.event_id])

    def test_segments_roll(self):
        for i in range(40):
            self.stream.append("x", {"i": i, "pad": "y" * 40})
        paths = list((self.root / "segments").glob("segment-*.jsonl"))
        self.assertGreater(len(paths), 1)

    def test_rewrite_forbidden(self):
        with self.assertRaises(AppendOnlyError):
            self.stream.rewrite()
        with self.assertRaises(AppendOnlyError):
            self.stream.delete_event("x")
        with self.assertRaises(AppendOnlyError):
            self.stream.truncate()

    def test_no_truncate_on_segment_file(self):
        self.stream.append("keep", {"v": 1})
        path = next((self.root / "segments").glob("segment-*.jsonl"))
        before = path.read_bytes()
        self.stream.append("more", {"v": 2})
        after = path.read_bytes()
        self.assertTrue(after.startswith(before))

    def test_streaming_not_read_text(self):
        """Build a multi-MB log and iterate line-by-line with bounded peak growth."""
        # ~2 MiB synthetic log across segments
        big = EventStream(self.root / "big", segment_max_bytes=64_000)
        payload = {"blob": "Z" * 200}
        n = 12_000
        for i in range(n):
            big.append("bulk", {**payload, "i": i})

        tracemalloc.start()
        before = tracemalloc.get_traced_memory()[1]
        count = 0
        for _event, _name, _off in big.iter_events():
            count += 1
        after = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()

        self.assertEqual(count, n)
        # Peak growth during iteration should stay far below the ~2.5 MiB log.
        # Allow generous headroom for interpreter noise but fail if whole log loaded.
        growth = after - before
        self.assertLess(
            growth,
            1_500_000,
            msg=f"iteration peak growth {growth} bytes looks like whole-log load",
        )

    def test_iter_after_event_id(self):
        a = self.stream.append("a", {})
        b = self.stream.append("b", {})
        c = self.stream.append("c", {})
        ids = [e.event_id for e, _, _ in self.stream.iter_events(after_event_id=a.event_id)]
        self.assertEqual(ids, [b.event_id, c.event_id])

    def test_window(self):
        for i in range(10):
            self.stream.append("w", {"i": i})
        window = list(self.stream.iter_window(max_events=3))
        self.assertEqual(len(window), 3)
        self.assertEqual([e.payload["i"] for e in window], [7, 8, 9])


if __name__ == "__main__":
    unittest.main()
