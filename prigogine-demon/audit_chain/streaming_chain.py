"""Incremental audit-chain loader/verifier with a checkpoint cursor.

Prototype for A's `audit/state_machine.py` module-level singleton
(`state = FerrymanState()`, line 1225), which on every process start does
`json.load` of the ~108 MB base `events.json` plus all audit segments into
one in-memory `event_log`.

This prototype (NOT deployed, does not import or modify A):
  - streams the base `events.json` "events" array object by object with
    json.JSONDecoder.raw_decode over a bounded buffer (never whole-file),
  - streams segment-*.jsonl line by line,
  - verifies, per event: self-hash == _canonical_event_hash(event) (same
    normalization as A, including the legacy termination-tail exemption
    shape), and prev_hash == previous event's stored hash,
  - stores a checkpoint: per-file identity + byte offset of the next event,
    running prev hash, counts, derived gear, so a restart verifies only the
    new tail.

Fail-closed: any mismatch sets verified_ok=False and stops; the checkpoint is
not advanced past the bad event.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

# Same as A audit/state_machine.py:243-246
TERMINATION_EVENT_TYPES = (
    "TASK_COMPLETE", "TASK_ERROR", "CIRCUIT_BREAKER",
    "USER_INTERRUPT", "SHUTDOWN",
)
GENESIS = "0" * 64
GEAR_NAMES = {1: "EMBRACE", 2: "EXPLORE", 3: "ADAPT", 4: "LET_GO", 5: "G5"}
CHECKPOINT_VERSION = 2  # v2: derived_gear only from event_type == "GEAR_SWITCH" (A rule)
# v1 checkpoints may hold a derived_gear taken from non-switch events that carry
# new_gear (TOOL_CALL / INTENT_BLOCK / ...), so they are not trusted.
GEAR_SWITCH_EVENT_TYPE = "GEAR_SWITCH"  # A audit/state_machine.py:595
# slice 22: sticky derived fact "the chain has carried a PREFIX_DIVERGENCE event".
PREFIX_DIVERGENCE_EVENT_TYPE = "PREFIX_DIVERGENCE"
PREFIX_DIVERGENCE_SEEN_KEY = "prefix_divergence_seen"


def _canonical_event_hash(event: dict) -> str:
    """Identical to A audit/state_machine.py:230-237."""
    return hashlib.sha256(
        json.dumps(
            {k: v for k, v in event.items() if k != "hash"},
            sort_keys=True, default=str,
        ).encode()
    ).hexdigest()


def self_hash_status(event: dict) -> str:
    """'ok', 'legacy_termination_exempt' or 'mismatch' (A _validate_disk_tail logic)."""
    declared = event.get("hash")
    if not declared:
        return "no_hash"
    if _canonical_event_hash(event) == declared:
        return "ok"
    event_type = event.get("event_type")
    if (
        event_type in TERMINATION_EVENT_TYPES
        and event.get("termination_reason") == str(event_type).lower()
        and _canonical_event_hash(
            {k: v for k, v in event.items() if k != "termination_reason"}
        ) == declared
    ):
        return "legacy_termination_exempt"
    return "mismatch"


def _parse_gear(v: Any) -> Optional[int]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, float) and not v.is_integer():
        return None
    try:
        g = int(v)
    except (TypeError, ValueError):
        return None
    return g if g in GEAR_NAMES else None


# ---------------------------------------------------------------- streaming readers

def _identity(path: Path) -> Optional[dict]:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return {"dev": st.st_dev, "ino": st.st_ino, "size": st.st_size}


def iter_base_events(path: Path, start: int = 0, bufsize: int = 1 << 20) -> Iterator[tuple[dict, int, int]]:
    """Yield (event, start_offset, end_offset) from base events.json 'events' array.

    start: byte offset of the next array element (0 = find the array start).
    Memory is bounded by bufsize plus the largest single event.
    """
    dec = json.JSONDecoder()
    with open(path, "rb") as fh:
        if start:
            fh.seek(start)
            pos = start
        else:
            pos = 0
        buf = b""
        eof = False

        def fill() -> bool:
            nonlocal buf, eof
            if eof:
                return False
            chunk = fh.read(bufsize)
            if not chunk:
                eof = True
                return False
            buf += chunk
            return True

        if not start:
            # locate '"events"' then '[' at top level (simple scan over stream)
            needle = b'"events"'
            while True:
                i = buf.find(needle)
                if i >= 0:
                    j = buf.find(b"[", i + len(needle))
                    if j >= 0:
                        pos += j + 1
                        buf = buf[j + 1:]
                        break
                keep = len(needle)
                if len(buf) > keep:
                    pos += len(buf) - keep
                    buf = buf[-keep:]
                if not fill():
                    raise ValueError("events array not found in base")

        while True:
            # skip whitespace / commas
            k = 0
            while k < len(buf) and buf[k] in b" \t\r\n,":
                k += 1
            if k:
                pos += k
                buf = buf[k:]
            if not buf:
                if not fill():
                    return
                continue
            if buf[:1] == b"]":
                return
            while True:
                obj = end = None
                text = _decode_prefix(buf)
                if text is not None:
                    try:
                        obj, end = dec.raw_decode(text)
                        break
                    except json.JSONDecodeError:
                        pass
                if not fill():
                    # incomplete trailing object: do not consume
                    return
            if not isinstance(obj, dict):
                raise ValueError("non-object event in base")
            consumed = len(text[:end].encode("utf-8"))
            start_off = pos
            pos += consumed
            buf = buf[consumed:]
            yield obj, start_off, pos


def _decode_prefix(buf: bytes) -> Optional[str]:
    """Decode buf as UTF-8, dropping an incomplete multibyte char at the end."""
    try:
        return buf.decode("utf-8")
    except UnicodeDecodeError as e:
        if e.reason == "unexpected end of data":
            return buf[:e.start].decode("utf-8")
        raise


class SegmentIntegrityError(ValueError):
    """A segment line cannot be confirmed as a complete event object."""

    def __init__(self, path: Path, offset: int, kind: str):
        self.path = Path(path)
        self.offset = int(offset)
        self.kind = str(kind)
        super().__init__(f"{self.path}:{self.offset}: {self.kind}")


def iter_segment_events(path: Path, start: int = 0) -> Iterator[tuple[dict, int, int]]:
    """Yield only complete, valid event objects; corrupt lines are unconfirmable.

    A bad JSON line or a non-newline-terminated tail is never treated as absence:
    callers must translate SegmentIntegrityError into their fail-closed result.
    """
    with open(path, "rb") as fh:
        fh.seek(start)
        while True:
            line_start = fh.tell()
            raw = fh.readline()
            if not raw:
                return
            if not raw.endswith(b"\n"):
                raise SegmentIntegrityError(path, line_start, "segment_torn_tail")
            try:
                text = raw.decode("utf-8").strip()
            except UnicodeDecodeError as exc:
                raise SegmentIntegrityError(path, line_start, "segment_invalid_utf8") from exc
            if not text:
                continue
            try:
                obj = json.loads(text)
            except ValueError as exc:
                raise SegmentIntegrityError(path, line_start, "segment_invalid_json") from exc
            if not isinstance(obj, dict):
                raise SegmentIntegrityError(path, line_start, "segment_non_object")
            yield obj, line_start, fh.tell()


def segment_paths(seg_dir: Path) -> list[Path]:
    def idx(p: Path) -> int:
        try:
            return int(p.name[len("segment-"):-len(".jsonl")])
        except ValueError:
            return 0
    if not seg_dir.exists():
        return []
    return sorted([p for p in seg_dir.iterdir()
                   if p.name.startswith("segment-") and p.name.endswith(".jsonl")], key=idx)



# ---------------------------------------------------------------- checkpoint + verifier # ---------------------------------------------------------------- checkpoint + verifier

DEFAULT_BLOCK_SIZE = 1 << 20  # 1 MiB fixed blocks over the verified prefix


def _block_hashes(path: Path, upto: int, block_size: int = DEFAULT_BLOCK_SIZE) -> list[str]:
    """SHA-256 of each fixed-size block of [0, upto); last block may be partial.

    Streams one block at a time (memory bounded by block_size).
    """
    out: list[str] = []
    if upto <= 0:
        return out
    with open(path, "rb") as fh:
        remaining = int(upto)
        while remaining > 0:
            chunk = fh.read(min(block_size, remaining))
            if not chunk:
                break
            out.append(hashlib.sha256(chunk).hexdigest())
            remaining -= len(chunk)
    return out


def _blocks_match(path: Path, upto: int, stored: list[str], block_size: int) -> bool:
    return _block_hashes(path, upto, block_size) == list(stored)



@dataclass
class VerifyResult:
    ok: bool
    events_verified_this_run: int = 0
    total_verified: int = 0
    bytes_read_estimate: int = 0
    started_from_checkpoint: bool = False
    checkpoint_reset: Optional[str] = None
    error: Optional[dict] = None
    legacy_exemptions: list = field(default_factory=list)
    derived_gear: Optional[int] = None
    gear_status: str = "unknown"


class ChainVerifier:
    def __init__(self, base_path: Path | str, seg_dir: Path | str, checkpoint_path: Path | str,
                 *, block_size: int = DEFAULT_BLOCK_SIZE, fingerprint: str = "blocks",
                 with_mmr: bool = False):
        """fingerprint: 'blocks' (fixed-size block hashes) or 'edges' (old first/last 4 KiB)."""
        self.base_path = Path(base_path)
        self.seg_dir = Path(seg_dir)
        self.checkpoint_path = Path(checkpoint_path)
        self.block_size = int(block_size)
        if fingerprint not in ("blocks", "edges"):
            raise ValueError("fingerprint must be 'blocks' or 'edges'")
        self.fingerprint = fingerprint
        self.with_mmr = bool(with_mmr)

    def _load_ckpt(self) -> Optional[dict]:
        try:
            with open(self.checkpoint_path, "r", encoding="utf-8") as fh:
                c = json.load(fh)
            return c if isinstance(c, dict) and c.get("version") == CHECKPOINT_VERSION else None
        except (OSError, ValueError):
            return None

    def _save_ckpt(self, c: dict) -> None:
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".ckpt-", dir=self.checkpoint_path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(c, fh, ensure_ascii=False, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.checkpoint_path)

    def _sources(self) -> list[tuple[str, Path]]:
        out = [("base", self.base_path)]
        out += [(p.name, p) for p in segment_paths(self.seg_dir)]
        return out

    def verify(self) -> VerifyResult:
        res = VerifyResult(ok=True)
        ck = self._load_ckpt()
        files_ck = (ck or {}).get("files", {})
        sources = self._sources()

        # Validate checkpoint against current files (append-only: same inode, not shrunk,
        # and the verified prefix fingerprint unchanged).
        use_ck = ck is not None and ck.get("verified_ok", False)
        if ck is not None and not ck.get("verified_ok", False):
            res.checkpoint_reset = "previous_run_failed"
        if use_ck:
            known = [n for n, _ in sources]
            for name, meta in files_ck.items():
                if name not in known:
                    use_ck = False
                    res.checkpoint_reset = f"file_missing:{name}"
                    break
            for name, path in sources:
                meta = files_ck.get(name)
                if meta is None:
                    continue
                ident = _identity(path)
                if ident is None or ident["dev"] != meta["dev"] or ident["ino"] != meta["ino"]:
                    use_ck = False
                    res.checkpoint_reset = f"inode_changed:{name}"
                    break
                if ident["size"] < meta["size_at_verify"]:
                    use_ck = False
                    res.checkpoint_reset = f"file_shrank:{name}"
                    break
                if self.fingerprint == "blocks":
                    if meta.get("fp_scheme") != "blocks" or int(meta.get("block_size") or 0) != self.block_size:
                        use_ck = False
                        res.checkpoint_reset = f"fingerprint_scheme_changed:{name}"
                        break
                    if not _blocks_match(path, int(meta["offset"]), meta.get("block_hashes") or [], self.block_size):
                        use_ck = False
                        res.checkpoint_reset = f"prefix_changed:{name}"
                        break
                elif _prefix_fp(path, meta["offset"]) != meta.get("prefix_fp"):
                    use_ck = False
                    res.checkpoint_reset = f"prefix_changed:{name}"
                    break

        # slice 22: sticky, monotonic. Carried from whatever checkpoint exists on disk,
        # even when that checkpoint is not usable as a cursor (reset): a reset re-reads
        # the prefix from genesis, but a rewritten prefix may no longer hold the event.
        divergence_seen = bool(ck is not None and ck.get(PREFIX_DIVERGENCE_SEEN_KEY))
        if use_ck:
            prev_hash = ck["prev_hash"]
            total = ck["total_verified"]
            gear = ck.get("derived_gear")
            gear_status = ck.get("gear_status", "unknown")
            exemptions = list(ck.get("legacy_exemptions", []))
            res.started_from_checkpoint = True
        else:
            prev_hash = GENESIS
            total = 0
            gear = None
            gear_status = "unknown"
            exemptions = []

        new_files: dict[str, dict] = {}
        stop = False
        for name, path in sources:
            ident = _identity(path)
            if ident is None:
                continue
            meta = files_ck.get(name) if use_ck else None
            offset = int(meta["offset"]) if meta else 0
            last_off = offset
            try:
                it = iter_base_events(path, offset) if name == "base" else iter_segment_events(path, offset)
                for ev, s_off, e_off in it:
                    status = self_hash_status(ev)
                    if status == "legacy_termination_exempt":
                        exemptions.append(ev.get("event_id"))
                    elif status != "ok":
                        res.ok = False
                        res.error = {"kind": f"self_hash_{status}", "source": name,
                                     "event_id": ev.get("event_id"), "byte_offset": s_off}
                        stop = True
                        break
                    if ev.get("prev_hash") != prev_hash:
                        res.ok = False
                        res.error = {"kind": "prev_hash_mismatch", "source": name,
                                     "event_id": ev.get("event_id"), "byte_offset": s_off}
                        stop = True
                        break
                    prev_hash = ev.get("hash")
                    total += 1
                    res.events_verified_this_run += 1
                    if ev.get("event_type") == PREFIX_DIVERGENCE_EVENT_TYPE:
                        divergence_seen = True  # sticky: never cleared
                    if ev.get("event_type") == GEAR_SWITCH_EVENT_TYPE:
                        # A writes new_gear only as the gear actually switched to
                        # (audit/state_machine.py:587-595). Other event types also carry
                        # new_gear (e.g. INTENT_BLOCK = required gear) and must not count.
                        g = _parse_gear(ev.get("new_gear"))
                        if g is None:
                            gear = None
                            gear_status = "unknown_gear_in_chain"
                        else:
                            gear = g
                            gear_status = "from_chain"
                    last_off = e_off
            except SegmentIntegrityError as exc:
                # Corrupt segment content is unconfirmable, not a missing event. Keep
                # the cursor at the last valid event and mark this verification failed.
                res.ok = False
                res.error = {"kind": exc.kind, "source": name, "byte_offset": exc.offset}
                stop = True
            ident_end = _identity(path) or ident
            entry = {
                "dev": ident_end["dev"], "ino": ident_end["ino"],
                "offset": last_off, "size_at_verify": ident_end["size"],
            }
            if self.fingerprint == "blocks":
                entry["fp_scheme"] = "blocks"
                entry["block_size"] = self.block_size
                entry["block_hashes"] = _block_hashes(path, last_off, self.block_size)
                old_mmr = (meta or {}).get("mmr") if use_ck else None
                if self.with_mmr or old_mmr:
                    # carry an existing MMR forward incrementally (slice 12); never drop it
                    from merkle_prefix import build_mmr, extend_mmr
                    if old_mmr and int(old_mmr.get("block_size", -1)) == self.block_size:
                        entry["mmr"] = extend_mmr(path, old_mmr, last_off)
                    else:
                        entry["mmr"] = build_mmr(path, last_off, self.block_size)
            else:
                entry["fp_scheme"] = "edges"
                entry["prefix_fp"] = _prefix_fp(path, last_off)
            new_files[name] = entry
            if stop:
                # keep remaining sources as previously checkpointed (not advanced)
                for n2, p2 in sources:
                    if n2 not in new_files:
                        m2 = files_ck.get(n2) if use_ck else None
                        if m2:
                            new_files[n2] = m2
                break

        res.total_verified = total
        res.legacy_exemptions = exemptions
        res.derived_gear = gear
        res.gear_status = gear_status
        self._save_ckpt({
            "version": CHECKPOINT_VERSION,
            "verified_ok": res.ok,
            "prev_hash": prev_hash,
            "total_verified": total,
            "files": new_files,
            "derived_gear": gear,
            "gear_status": gear_status,
            "legacy_exemptions": exemptions,
            "last_error": res.error,
            PREFIX_DIVERGENCE_SEEN_KEY: bool(divergence_seen),
        })
        return res


def _prefix_fp(path: Path, upto: int, nbytes: int = 4096) -> str:
    """Fingerprint of verified prefix: hash(first 4KiB + last 4KiB before offset + offset).

    Detects in-place rewrites of the verified region cheaply (bounded read)."""
    h = hashlib.sha256()
    h.update(str(int(upto)).encode())
    if upto <= 0:
        return h.hexdigest()
    with open(path, "rb") as fh:
        h.update(fh.read(min(nbytes, upto)))
        if upto > nbytes:
            fh.seek(max(nbytes, upto - nbytes))
            h.update(fh.read(upto - max(nbytes, upto - nbytes)))
    return h.hexdigest()
