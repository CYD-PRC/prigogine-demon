"""Explicit append-only invariant tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prigogine.event_stream import AppendOnlyError, EventStream


class TestAppendOnly(unittest.TestCase):
    def test_history_bytes_only_grow(self):
        with tempfile.TemporaryDirectory() as tmp:
            stream = EventStream(tmp, segment_max_bytes=10_000_000)
            snapshots = []
            for i in range(5):
                stream.append("e", {"i": i})
                blob = b""
                for p in sorted((Path(tmp) / "segments").glob("segment-*.jsonl")):
                    with open(p, "rb") as fh:
                        blob += fh.read()
                snapshots.append(blob)
            for earlier, later in zip(snapshots, snapshots[1:]):
                self.assertTrue(later.startswith(earlier))

    def test_public_mutation_api_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            stream = EventStream(tmp)
            for method in ("rewrite", "delete_event", "truncate"):
                with self.assertRaises(AppendOnlyError):
                    getattr(stream, method)()


if __name__ == "__main__":
    unittest.main()
