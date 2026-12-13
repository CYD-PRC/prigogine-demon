"""Slice 12: Merkle-mountain-range (MMR) fingerprint of the verified prefix.

What this gives and what it cannot give
---------------------------------------
* It does NOT make detecting an arbitrary middle in-place rewrite cheaper than reading
  the verified prefix. Any check that must catch a change at an unknown position has to
  read every byte of the prefix; a Merkle tree only compresses the *stored* fingerprint
  (O(log n) peaks instead of one hash per block).
* It DOES make append / resume bookkeeping incremental: when new bytes are appended, the
  MMR is extended from its peaks, re-reading at most the previous partial block plus the
  new bytes. Checkpoint size stays O(log n).

Layout of one file entry (checkpoint files[name]["mmr"]):
  block_size, full_blocks (sealed full blocks), tail_len (bytes in the partial last block),
  peaks: [[height, hex], ...] left-to-right, heights strictly decreasing.
Leaves are sealed only when a block is full; the partial tail block is hashed separately,
so a growing tail does not rewrite sealed leaves.

Domain separation: leaf = sha256(0x00 || index_be64 || len_be32 || block),
node = sha256(0x01 || left || right). The bagged root binds block_size, full_blocks and
the tail (len + hash).
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional


def _leaf(index: int, block: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + index.to_bytes(8, "big") + len(block).to_bytes(4, "big") + block).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def mmr_append(peaks: list[list], leaf: bytes) -> list[list]:
    peaks = [list(p) for p in peaks]
    height, node = 0, leaf
    while peaks and peaks[-1][0] == height:
        _, left = peaks.pop()
        node = _node(bytes.fromhex(left), node)
        height += 1
    peaks.append([height, node.hex()])
    return peaks


def mmr_root(peaks: list[list], block_size: int, full_blocks: int,
             tail_len: int, tail_hash: Optional[str]) -> str:
    if peaks:
        acc = bytes.fromhex(peaks[-1][1])
        for _, h in reversed(peaks[:-1]):
            acc = _node(bytes.fromhex(h), acc)
    else:
        acc = b"\x00" * 32
    h = hashlib.sha256()
    h.update(b"\x02")
    h.update(block_size.to_bytes(8, "big"))
    h.update(full_blocks.to_bytes(8, "big"))
    h.update(tail_len.to_bytes(8, "big"))
    h.update(bytes.fromhex(tail_hash) if tail_hash else b"\x00" * 32)
    h.update(acc)
    return h.hexdigest()


class _Counter:
    def __init__(self):
        self.bytes_read = 0


def _read_blocks(path: Path, start_block: int, end_block: int, block_size: int,
                 counter: Optional[_Counter] = None):
    """Yield (index, bytes) for full blocks [start_block, end_block)."""
    with open(path, "rb") as fh:
        fh.seek(start_block * block_size)
        for i in range(start_block, end_block):
            chunk = fh.read(block_size)
            if counter is not None:
                counter.bytes_read += len(chunk)
            if len(chunk) != block_size:
                raise OSError(f"short read at block {i} in {path.name}")
            yield i, chunk


def _read_range(path: Path, start: int, length: int, counter: Optional[_Counter] = None) -> bytes:
    if length <= 0:
        return b""
    with open(path, "rb") as fh:
        fh.seek(start)
        data = fh.read(length)
    if counter is not None:
        counter.bytes_read += len(data)
    if len(data) != length:
        raise OSError(f"short read in {path.name}")
    return data


def build_mmr(path: Path, upto: int, block_size: int, counter: Optional[_Counter] = None) -> dict:
    """Full build over [0, upto). Reads the whole prefix."""
    full = upto // block_size
    peaks: list[list] = []
    for i, chunk in _read_blocks(path, 0, full, block_size, counter):
        peaks = mmr_append(peaks, _leaf(i, chunk))
    tail_len = upto - full * block_size
    tail = _read_range(path, full * block_size, tail_len, counter)
    tail_hash = hashlib.sha256(tail).hexdigest() if tail_len else None
    return {
        "block_size": block_size, "full_blocks": full, "tail_len": tail_len,
        "tail_hash": tail_hash, "peaks": peaks,
        "root": mmr_root(peaks, block_size, full, tail_len, tail_hash),
    }


def extend_mmr(path: Path, old: dict, new_upto: int, counter: Optional[_Counter] = None) -> dict:
    """Extend an MMR that covered old_upto to new_upto >= old_upto (append-only growth).

    Reads only from the start of the old partial tail block to new_upto.
    """
    block = int(old["block_size"])
    old_upto = int(old["full_blocks"]) * block + int(old["tail_len"])
    if new_upto < old_upto:
        raise ValueError("prefix shrank")
    peaks = [list(p) for p in old["peaks"]]
    full_old = int(old["full_blocks"])
    full_new = new_upto // block
    # re-read old partial tail + everything new, split into full blocks
    start = full_old * block
    data = _read_range(path, start, new_upto - start, counter)
    idx = full_old
    pos = 0
    while idx < full_new:
        peaks = mmr_append(peaks, _leaf(idx, data[pos:pos + block]))
        idx += 1
        pos += block
    tail = data[pos:]
    tail_len = len(tail)
    tail_hash = hashlib.sha256(tail).hexdigest() if tail_len else None
    return {
        "block_size": block, "full_blocks": full_new, "tail_len": tail_len,
        "tail_hash": tail_hash, "peaks": peaks,
        "root": mmr_root(peaks, block, full_new, tail_len, tail_hash),
    }


def verify_mmr(path: Path, stored: dict, counter: Optional[_Counter] = None) -> tuple[bool, str]:
    """Recompute the MMR over the stored prefix length and compare. Reads the whole prefix.
    Any error -> (False, reason): fail closed."""
    try:
        block = int(stored["block_size"])
        upto = int(stored["full_blocks"]) * block + int(stored["tail_len"])
        if path.stat().st_size < upto:
            return False, "file_shorter_than_prefix"
        fresh = build_mmr(path, upto, block, counter)
    except Exception as exc:
        return False, f"check_failed:{type(exc).__name__}"
    if fresh["peaks"] != [list(p) for p in stored.get("peaks", [])] or fresh["root"] != stored.get("root"):
        return False, "prefix_changed"
    return True, "ok"
