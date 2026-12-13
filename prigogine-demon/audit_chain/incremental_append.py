"""Incremental append path for the audit-chain prototype (NOT deployed).

Mirrors A's append semantics from local copy
/workspace/entropy-inventory/src/audit/state_machine.py:
  - flock on <base>.lock around sync -> hash -> write (append_event 1154-1157)
  - tail anchor _validate_disk_tail (249-280), incl. legacy termination shape
  - gear_source gate (659-682) and state_restored=False refusal (659-665)
  - TOP-KEY gate (697-716), required keys (368-371)
  - APPEND-ONLY gate (717-792): count / max id monotonic, disk ids and
    (id, hash) pairs must be known
  - race guard (797-811): base stat changed since snapshot -> ChainRaceError

Differences (prototype):
  - does not load the chain; reads only the tail event (bounded backward read)
    and uses the checkpoint's prev_hash / count / last_event_id.
  - new events are appended to the last segment jsonl (A segmented mode).
  - base events.json is never rewritten.
  - any check that cannot be completed refuses the append (fail-closed).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from streaming_chain import (
    CHECKPOINT_VERSION,
    DEFAULT_BLOCK_SIZE,
    GENESIS,
    ChainVerifier,
    _canonical_event_hash,
    self_hash_status,
    segment_paths,
    GEAR_SWITCH_EVENT_TYPE,
    PREFIX_DIVERGENCE_EVENT_TYPE,
    PREFIX_DIVERGENCE_SEEN_KEY,
)

REQUIRED_TOP_KEYS = (  # A FerrymanState._REQUIRED_TOP_KEYS (368-371)
    "events", "current_gear", "control_entropy", "last_activity_time",
    "autogpt_sc", "autogpt_event_count", "autogpt_tool_calls", "gear_source",
)
TERMINATION_EVENT_TYPES = ("TASK_COMPLETE", "TASK_ERROR", "CIRCUIT_BREAKER",
                           "USER_INTERRUPT", "SHUTDOWN")


class AuditAppendError(RuntimeError):
    pass


class ChainRaceError(AuditAppendError):
    pass


class ChainTruncatedError(AuditAppendError):
    pass


class ChainAnchorError(AuditAppendError):
    pass


class ChainIntegrityError(AuditAppendError):
    pass


class WriterRoleError(AuditAppendError):
    """Slice 26: the writer's role may not append this kind of event."""


# Slice 26: writer roles for the audit-chain append path.
#   server -> may append any event, including GEAR_SWITCH (prototype simulation of A)
#   body   -> may append only its own result-class events (AUTH_DECISION, WORK_DONE,
#             POLL_OK). Anything else (GEAR_SWITCH, PREFIX_DIVERGENCE, ...) is refused
#             before anything is written.
#   side_current -> may append only PREFIX_DIVERGENCE (the side-current's irreversible divergence
#             record). It cannot append GEAR_SWITCH or change top-level current_gear, so a
#             local body that holds its side-current cannot use it to raise the gear.
# The role is fixed on the appender instance at construction; append() has no per-call
# role argument, so a caller holding a body-role appender cannot switch roles per call.
WRITER_ROLE_SERVER = "server"
WRITER_ROLE_BODY = "body"
WRITER_ROLE_SIDE_CURRENT = "side_current"
WRITER_ROLES = (WRITER_ROLE_SERVER, WRITER_ROLE_BODY, WRITER_ROLE_SIDE_CURRENT)
BODY_RESULT_EVENT_TYPES = frozenset({"AUTH_DECISION", "WORK_DONE", "POLL_OK"})
SIDE_CURRENT_EVENT_TYPES = frozenset({"PREFIX_DIVERGENCE"})
_ROLE_ALLOWED = {
    WRITER_ROLE_BODY: BODY_RESULT_EVENT_TYPES,
    WRITER_ROLE_SIDE_CURRENT: SIDE_CURRENT_EVENT_TYPES,
}


def role_view(appender: "IncrementalAppender", writer_role: str) -> "IncrementalAppender":
    """A second appender over the same files with the given writer role."""
    return IncrementalAppender(
        appender.base, appender.seg_dir, appender.ckpt,
        segment_max_bytes=appender.segment_max_bytes,
        block_size=appender.block_size,
        recheck_prefix_blocks=appender.recheck_prefix_blocks,
        prefix_check=appender.prefix_check,
        writer_role=writer_role,
    )


def body_view(appender: "IncrementalAppender") -> "IncrementalAppender":
    """A second appender over the same files whose writer role is 'body'."""
    return role_view(appender, WRITER_ROLE_BODY)


@dataclass
class AppendResult:
    event: dict
    segment: str
    checkpoint_updated: bool
    tail_bytes_read: int


def _stat_sig(path: Path):
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


# ----------------------------------------------------------- bounded tail read

def read_tail_segment_event(path: Path, max_scan: int = 8 << 20) -> tuple[Optional[dict], int, int]:
    """Return (last complete event, bytes_read, end_offset_of_complete_lines).

    Reads backwards in chunks until the previous newline; never reads whole file
    unless the last line is larger than max_scan (then refuses)."""
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        if size == 0:
            return None, 0, 0
        fh.seek(size - 1)
        if fh.read(1) != b"\n":
            raise ChainAnchorError("torn tail line in segment (no trailing newline)")
        end = size
        pos = size - 1  # position of final newline
        buf = b""
        read = 1
        while True:
            step = min(64 << 10, pos)
            if step == 0:
                line = buf
                break
            pos -= step
            fh.seek(pos)
            chunk = fh.read(step)
            read += step
            buf = chunk + buf
            nl = buf.rfind(b"\n")
            if nl >= 0:
                line = buf[nl + 1:]
                break
            if read > max_scan:
                raise ChainAnchorError("tail line exceeds max_scan; refusing")
    text = line.decode("utf-8").strip()
    if not text:
        raise ChainAnchorError("empty tail line")
    try:
        obj = json.loads(text)
    except ValueError as exc:
        raise ChainAnchorError(f"tail line not json: {exc}") from exc
    if not isinstance(obj, dict):
        raise ChainAnchorError("tail is not an object")
    return obj, read, end


def read_base_tail_meta(path: Path) -> dict:
    """Read only the top-level keys AFTER the events array close, bounded.

    Prototype base layout: '{"events": [...], "current_gear": 3, "gear_source": "api"}'.
    Scans backward for the last ']' that closes the events array.
    """
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        step = min(size, 1 << 20)
        fh.seek(size - step)
        tail = fh.read(step)
    idx = tail.rfind(b"]")
    if idx < 0:
        raise ChainIntegrityError("cannot locate end of events array in base tail window")
    rest = tail[idx + 1:].strip()
    if not (rest.startswith(b",") and rest.endswith(b"}")):
        # no trailing keys or unexpected layout
        if rest == b"}":
            return {}
        raise ChainIntegrityError("unexpected base tail layout")
    obj = json.loads(b"{" + rest[1:])
    return obj


def read_base_last_event(path: Path, max_scan: int = 64 << 20) -> tuple[dict, int]:
    """Last event in the base events array via a bounded backward scan of the array close.

    Escapes inside strings make a naive backward scan ambiguous, so once the object
    start is bracketed, confirm by forward raw_decode; widen if it does not parse.
    """
    dec = json.JSONDecoder()
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        step = min(size, 64 << 10)
        while True:
            fh.seek(size - step)
            tail = fh.read(step)
            close = tail.rfind(b"]")
            if close >= 0:
                body = tail[:close].rstrip()
                depth = 0
                start = None
                for i in range(len(body) - 1, -1, -1):
                    c = body[i]
                    if c in (0x7D, 0x5D):
                        depth += 1
                    elif c in (0x7B, 0x5B):
                        depth -= 1
                        if depth == 0:
                            start = i
                            break
                if start is not None and body[start] == 0x7B:
                    try:
                        text = body[start:].decode("utf-8")
                        obj, consumed = dec.raw_decode(text)
                        if isinstance(obj, dict) and not text[consumed:].strip().rstrip(",").strip():
                            return obj, step
                    except (ValueError, UnicodeDecodeError):
                        pass
            if step >= size or step >= max_scan:
                raise ChainAnchorError("cannot isolate last base event in bounded window")
            step = min(size, max_scan, step * 4)


# ----------------------------------------------------------- appender

class IncrementalAppender:
    def __init__(self, base_path, seg_dir, checkpoint_path, *,
                 segment_max_bytes: int = 8 << 20, block_size: int = DEFAULT_BLOCK_SIZE,
                 recheck_prefix_blocks: bool = False, prefix_check: str = "none",
                 writer_role: str = WRITER_ROLE_SERVER):
        # slice 26: default "server" keeps every pre-slice-26 caller unchanged; a local
        # body is handed a body-role appender (see body_view / LocalBody.bind_audit).
        if writer_role not in WRITER_ROLES:
            raise ValueError(f"writer_role must be one of {WRITER_ROLES}")
        self._writer_role = writer_role
        self.base = Path(base_path)
        self.seg_dir = Path(seg_dir)
        self.ckpt = Path(checkpoint_path)
        self.segment_max_bytes = int(segment_max_bytes)
        self.block_size = int(block_size)
        self.recheck_prefix_blocks = bool(recheck_prefix_blocks)
        if prefix_check not in ("none", "blocks", "mmr"):
            raise ValueError("prefix_check must be none|blocks|mmr")
        self.prefix_check = prefix_check
        self.prefix_bytes_read = 0
        self.lock_path = Path(str(self.base) + ".lock")
        self.seg_state = self.seg_dir / "state.json"

    def set_top_level_current_gear(self, gear: Any) -> dict:
        """Slice 26: server-role write of A's top-level current_gear (segmented
        audit-segments/state.json overlay). Body role -> WriterRoleError, nothing written.

        Holds the same <base>.lock flock as append. Only the `current_gear` key of
        audit-segments/state.json is changed (other keys kept); the file is replaced
        atomically. Base events.json is never rewritten. Illegal gear values are refused
        so the server cannot write a value the cross-check would read as illegal.
        Returns {"previous": ..., "current_gear": gear}.
        """
        if self._writer_role != WRITER_ROLE_SERVER:
            raise WriterRoleError(
                f"writer_role={self._writer_role} cannot change top-level current_gear")
        from streaming_chain import _parse_gear as _pg
        g = _pg(gear)
        if g is None:
            raise AuditAppendError(f"illegal top-level current_gear: {gear!r}")
        with open(self.lock_path, "a") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                state: dict = {}
                if self.seg_state.exists():
                    try:
                        v = json.loads(self.seg_state.read_text(encoding="utf-8"))
                    except (OSError, ValueError) as exc:
                        raise ChainIntegrityError(f"segment state.json unreadable: {exc}") from exc
                    if not isinstance(v, dict):
                        raise ChainIntegrityError("segment state.json is not an object")
                    state = dict(v)
                prev = state.get("current_gear")
                state["current_gear"] = g
                self.seg_dir.mkdir(parents=True, exist_ok=True)
                tmp = self.seg_state.with_name(f".{self.seg_state.name}.tmp")
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(state, fh, ensure_ascii=False, sort_keys=True)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.seg_state)
                return {"previous": prev, "current_gear": g}
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN)

    # -- checkpoint -----------------------------------------------------
    def _load_ckpt(self) -> Optional[dict]:
        try:
            c = json.loads(self.ckpt.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(c, dict) or c.get("version") != CHECKPOINT_VERSION:
            return None
        return c

    def _save_ckpt(self, c: dict) -> None:
        tmp = self.ckpt.with_name(f".{self.ckpt.name}.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(c, fh, ensure_ascii=False, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.ckpt)

    @property
    def writer_role(self) -> str:
        return self._writer_role

    def check_writer_role(self, event_type: Any) -> None:
        """Slice 26: body role -> only result-class events. Raises WriterRoleError."""
        allowed = _ROLE_ALLOWED.get(self._writer_role)
        if allowed is not None and event_type not in allowed:
            raise WriterRoleError(
                f"writer_role={self._writer_role} cannot append event_type={event_type!r}; "
                f"allowed: {sorted(allowed)}")

    # -- tail ------------------------------------------------------------
    def _locate_tail(self) -> tuple[Optional[dict], str, int]:
        segs = segment_paths(self.seg_dir)
        for p in reversed(segs):
            ev, read, _end = read_tail_segment_event(p)
            if ev is not None:
                return ev, p.name, read
        if self.base.exists():
            ev, read = read_base_last_event(self.base)
            return ev, "base", read
        return None, "", 0

    def _disk_state(self) -> tuple[dict, set]:
        """Top-level state as A sees it: base top-level keys, then audit-segments/state.json
        overlaid (_sync_segment_state 196-206: segment state is what the process restores).
        Returns (state, key set known present)."""
        state: dict = {}
        keys: set = set()
        if self.base.exists():
            with open(self.base, "rb") as fh:
                head = fh.read(4096)
            if b'"events"' in head:
                keys.add("events")
            meta = read_base_tail_meta(self.base)
            state.update(meta)
            keys.update(meta)
        if self.seg_state.exists():
            try:
                v = json.loads(self.seg_state.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ChainIntegrityError(f"segment state.json unreadable: {exc}") from exc
            if not isinstance(v, dict):
                raise ChainIntegrityError("segment state.json is not an object")
            state.update(v)
            keys.update(v)
        return state, keys

    # -- append ----------------------------------------------------------
    def append(self, event: dict, *, memory_gear_source: Optional[str] = None,
               state_restored: bool = True,
               _test_hook_before_write=None, event_builder=None) -> AppendResult:
        """event_builder (slice 9): optional callable(ck) -> event dict, invoked INSIDE
        the same flock after the tail/checkpoint has been verified, so a decision can
        use the verified checkpoint (e.g. derived_gear) without a read/append race."""
        event = dict(event) if event is not None else None
        with open(self.lock_path, "a") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                return self._append_locked(event, memory_gear_source, state_restored,
                                           _test_hook_before_write, event_builder)
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN)

    def _append_locked(self, event, memory_gear_source, state_restored, hook,
                       event_builder=None) -> AppendResult:
        # snapshot for race guard (A 797-811 uses size/mtime of events.json)
        base_sig = _stat_sig(self.base)
        seg_sigs = self._segments_snapshot()
        self.prefix_bytes_read = 0

        ck = self._load_ckpt()
        if ck is None:
            raise ChainIntegrityError("no valid checkpoint; run streaming verify first")
        if not ck.get("verified_ok", False):
            raise ChainIntegrityError("checkpoint records a failed verification; refusing append")

        # checkpoint file identity must still match (detect replace/shrink)
        files_ck = ck.get("files", {})
        sources = [("base", self.base)] + [(p.name, p) for p in segment_paths(self.seg_dir)]
        known = {n for n, _ in sources}
        for n in files_ck:
            if n not in known:
                raise ChainTruncatedError(f"checkpoint file missing on disk: {n}")
        for n, p in sources:
            m = files_ck.get(n)
            ident = _stat_sig(p)
            if m is None:
                # a segment created after the checkpoint: treated as suffix,
                # verified below against the checkpoint prev_hash.
                continue
            if ident is None:
                raise ChainTruncatedError(f"missing {n}")
            if ident[0] != m["dev"] or ident[1] != m["ino"]:
                raise ChainIntegrityError(f"inode changed: {n}")
            if ident[2] < m["size_at_verify"]:
                raise ChainTruncatedError(f"file shrank: {n}")
            if self.recheck_prefix_blocks or self.prefix_check == "blocks":
                from streaming_chain import _blocks_match
                self.prefix_bytes_read += int(m["offset"])
                if not _blocks_match(p, int(m["offset"]), m.get("block_hashes") or [], self.block_size):
                    raise ChainIntegrityError(f"verified prefix changed: {n}")
            if self.prefix_check == "mmr":
                from merkle_prefix import verify_mmr, _Counter
                stored = m.get("mmr")
                if not stored:
                    raise ChainIntegrityError(f"no mmr fingerprint in checkpoint: {n}")
                ctr = _Counter()
                ok, why = verify_mmr(p, stored, ctr)
                self.prefix_bytes_read += ctr.bytes_read
                if not ok:
                    raise ChainIntegrityError(f"verified prefix check failed ({why}): {n}")

        # --- tail event (bounded read) ---
        tail, tail_src, tail_read = self._locate_tail()
        ck_prev = ck.get("prev_hash") or GENESIS
        ck_count = int(ck.get("total_verified") or 0)
        if tail is None:
            if ck_count != 0:
                raise ChainTruncatedError("checkpoint has events but disk tail absent")
            tail_hash = GENESIS
            tail_id = 0
        else:
            status = self_hash_status(tail)
            if status not in ("ok", "legacy_termination_exempt"):
                raise ChainAnchorError(f"tail anchor {status} at {tail_src} event_id={tail.get('event_id')}")
            tail_hash = tail.get("hash")
            tail_id = int(tail.get("event_id") or 0)
            if tail_hash != ck_prev or self._unverified_suffix(ck, tail_src):
                # disk tail differs from checkpoint tail: either new events were
                # appended by another writer after the checkpoint, or rewritten.
                # Bring checkpoint forward by verifying only the suffix.
                if tail_hash != ck_prev and not self._unverified_suffix(ck, tail_src):
                    # nothing was appended after the checkpoint, yet the tail changed:
                    # in-place rewrite of the verified tail. Never adopt it.
                    raise ChainAnchorError("verified tail rewritten in place (tail hash != checkpoint prev_hash)")
                ck = self._advance_checkpoint_over_suffix(ck)
                if tail_hash != ck.get("prev_hash"):
                    raise ChainAnchorError("disk tail does not match checkpoint after suffix verify")
                ck_count = int(ck.get("total_verified") or 0)

        # --- state gates ---
        if state_restored is False:  # A 659-665
            raise ChainIntegrityError("state_restored=False")
        if not self.base.exists():
            raise ChainIntegrityError("base events.json missing; refusing append (no rebuild)")
        disk_state, disk_keys = self._disk_state()
        missing = [k for k in REQUIRED_TOP_KEYS if k not in disk_keys]  # A TOP-KEY 697-716
        if missing:
            raise ChainIntegrityError(f"missing top keys: {missing}")
        disk_source = disk_state.get("gear_source")  # A gear_source gate 666-682
        if memory_gear_source == "auto" and disk_source is not None and disk_source != "auto":
            raise ChainIntegrityError("gear_source default would overwrite disk truth")

        if event_builder is not None:
            event = dict(event_builder(ck))
            if not isinstance(event, dict):
                raise ChainIntegrityError("event_builder did not return an event")

        # slice 26 writer-role gate: checked on the final event (after event_builder),
        # before ids/hashes are assigned and before any write.
        self.check_writer_role((event or {}).get("event_type"))

        # --- build event (A append_event 1172-1182) ---
        event["event_id"] = ck_count + 1
        event["timestamp"] = event.get("timestamp", time.time())
        event["prev_hash"] = tail_hash
        if event.get("event_type") in TERMINATION_EVENT_TYPES:
            event["termination_reason"] = event.get("event_type", "unknown").lower()
        event["hash"] = _canonical_event_hash(event)

        # APPEND-ONLY gate (A 717-792), incremental form: the new event must extend
        # count by one and must not regress max id.
        if event["event_id"] <= tail_id:
            raise ChainTruncatedError(f"max event_id regressed: {event['event_id']} <= {tail_id}")

        if hook is not None:
            hook()

        # race guard: base or segments changed since snapshot
        if _stat_sig(self.base) != base_sig:
            raise ChainRaceError("base stat changed")
        if self._segments_snapshot() != seg_sigs:
            raise ChainRaceError("segment stat changed")

        # --- write (append only) ---
        segs = segment_paths(self.seg_dir)
        self.seg_dir.mkdir(parents=True, exist_ok=True)
        if segs and segs[-1].stat().st_size < self.segment_max_bytes:
            target = segs[-1]
        else:
            idx = 1
            if segs:
                idx = int(segs[-1].name[len("segment-"):-len(".jsonl")]) + 1
            target = self.seg_dir / f"segment-{idx:06d}.jsonl"
            # exclusive create: never adopt/overwrite a segment someone else created
            os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        line = (json.dumps(event, ensure_ascii=False, sort_keys=True, default=str) + "\n").encode()
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)

        # --- advance checkpoint by the one new event (no rescan) ---
        self._checkpoint_after_append(ck, target, event)
        return AppendResult(event=event, segment=target.name, checkpoint_updated=True,
                            tail_bytes_read=tail_read)

    def _segments_snapshot(self) -> dict:
        snap = {p.name: _stat_sig(p) for p in segment_paths(self.seg_dir)}
        snap["__state__"] = _stat_sig(self.seg_state)
        return snap

    @staticmethod
    def _segment_is_empty(p: Path) -> bool:
        try:
            return p.stat().st_size == 0
        except FileNotFoundError:
            return True

    def _unverified_suffix(self, ck: dict, tail_src: str) -> bool:
        """True if bytes exist on disk after the checkpoint (another writer, or our own
        crash between segment write and checkpoint save). Base is the immutable
        checkpoint in segmented mode (A 25-26); its trailing top-level keys sit after
        the events-array offset, so base growth is judged by size_at_verify."""
        files = ck.get("files", {})
        bm = files.get("base")
        if self.base.exists():
            if bm is None or self.base.stat().st_size != int(bm["size_at_verify"]):
                return True
        for q in segment_paths(self.seg_dir):
            size = q.stat().st_size
            m = files.get(q.name)
            if m is None:
                if size > 0:
                    return True
                continue
            if size > int(m["offset"]):
                return True
        return False

    def _advance_checkpoint_over_suffix(self, ck: dict) -> dict:
        v = ChainVerifier(self.base, self.seg_dir, self.ckpt, block_size=self.block_size)
        r = v.verify()
        if not r.ok:
            raise ChainAnchorError(f"suffix verify failed: {r.error}")
        if not r.started_from_checkpoint:
            # the verifier could only proceed by discarding the checkpoint (prefix
            # rewritten / inode changed / shrank): refuse instead of adopting.
            raise ChainIntegrityError(f"checkpoint not usable for suffix: {r.checkpoint_reset}")
        return self._load_ckpt() or ck

    def _checkpoint_after_append(self, ck: dict, target: Path, event: dict) -> None:
        files = dict(ck.get("files", {}))
        st = target.stat()
        name = target.name
        old = files.get(name)
        block = self.block_size
        size = st.st_size
        if old and old.get("ino") == st.st_ino and old.get("fp_scheme") == "blocks":
            hashes = list(old.get("block_hashes") or [])
            old_off = int(old["offset"])
            full_blocks = old_off // block
            hashes = hashes[:full_blocks]  # drop old partial tail block
            with open(target, "rb") as fh:
                fh.seek(full_blocks * block)
                remaining = size - full_blocks * block
                while remaining > 0:
                    chunk = fh.read(min(block, remaining))
                    if not chunk:
                        break
                    hashes.append(hashlib.sha256(chunk).hexdigest())
                    remaining -= len(chunk)
        else:
            hashes = []
            with open(target, "rb") as fh:
                remaining = size
                while remaining > 0:
                    chunk = fh.read(min(block, remaining))
                    if not chunk:
                        break
                    hashes.append(hashlib.sha256(chunk).hexdigest())
                    remaining -= len(chunk)
        files[name] = {
            "dev": st.st_dev, "ino": st.st_ino, "offset": size, "size_at_verify": size,
            "fp_scheme": "blocks", "block_size": block, "block_hashes": hashes,
        }
        if old and old.get("mmr"):
            from merkle_prefix import extend_mmr
            from merkle_prefix import build_mmr
            old_upto = int(old["mmr"]["full_blocks"]) * int(old["mmr"]["block_size"]) + int(old["mmr"]["tail_len"])
            if old_upto <= size:
                files[name]["mmr"] = extend_mmr(target, old["mmr"], size)  # errors propagate
            else:
                # never rebuild an MMR over a shrunken prefix: that would bless a truncation
                raise ChainTruncatedError(f"mmr prefix longer than file: {name}")
        elif not (old and old.get("mmr")) and any((f or {}).get("mmr") for f in files.values()):
            # new segment while the checkpoint carries MMRs: build one for it (small file)
            from merkle_prefix import build_mmr
            files[name]["mmr"] = build_mmr(target, size, self.block_size)
        new = dict(ck)
        new["files"] = files
        new["prev_hash"] = event["hash"]
        new["total_verified"] = int(ck.get("total_verified") or 0) + 1
        new["verified_ok"] = True
        new["last_error"] = None
        status = self_hash_status(event)
        if status == "legacy_termination_exempt":
            new["legacy_exemptions"] = list(ck.get("legacy_exemptions") or []) + [event.get("event_id")]
        if event.get("event_type") == GEAR_SWITCH_EVENT_TYPE:  # A audit/state_machine.py:595
            from streaming_chain import _parse_gear
            g = _parse_gear(event.get("new_gear"))
            new["derived_gear"] = g
            new["gear_status"] = "from_chain" if g is not None else "unknown_gear_in_chain"
        # slice 22: the appended event itself is read here; PREFIX_DIVERGENCE sets the
        # sticky checkpoint flag. new = dict(ck) keeps any earlier True (monotonic).
        # This event never touches derived_gear.
        if event.get("event_type") == PREFIX_DIVERGENCE_EVENT_TYPE:
            new[PREFIX_DIVERGENCE_SEEN_KEY] = True
        self._save_ckpt(new)
