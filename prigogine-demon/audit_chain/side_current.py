"""Slice 21: side-current validator for sealed-prefix divergence (Prigogine Demon).

Not on the live path. Each step verifies exactly one sealed file (base or one
segment) against the audit checkpoint's stored block hashes (or MMR if present).
Cursor advances round-robin; after the last file it wraps to the first.

On mismatch:
  - record divergence in local side-current state (discardable)
  - try to append an irreversible PREFIX_DIVERGENCE event to the audit chain
  - if that append fails, keep the local record only
Thereafter cross-checked gear is unknown and authorization denies. Body loop
is not fenced; history is not rolled back. The window between rewrite and the
side-current discovering it is an accepted irreversible cost.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Optional

from streaming_chain import (
    CHECKPOINT_VERSION,
    DEFAULT_BLOCK_SIZE,
    _block_hashes,
    _identity,
    segment_paths,
)

PREFIX_DIVERGENCE = "PREFIX_DIVERGENCE"
SIDE_CURRENT_VERSION = 1


def default_side_path(audit_checkpoint: Path | str) -> Path:
    p = Path(audit_checkpoint)
    return p.with_name("side_current.json")


def _canonical(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _self_hash(doc: dict) -> str:
    body = {k: v for k, v in doc.items() if k != "self_sha256"}
    return hashlib.sha256(_canonical(body)).hexdigest()


def _load_json(path: Path) -> Optional[dict]:
    try:
        c = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return c if isinstance(c, dict) else None


def _save_json_atomic(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _block_hashes_counted(path: Path, upto: int, block_size: int) -> tuple[list[str], int]:
    """Same as streaming_chain._block_hashes, also returns bytes read."""
    out: list[str] = []
    read = 0
    if upto <= 0:
        return out, 0
    with open(path, "rb") as fh:
        remaining = int(upto)
        while remaining > 0:
            chunk = fh.read(min(block_size, remaining))
            if not chunk:
                break
            out.append(hashlib.sha256(chunk).hexdigest())
            read += len(chunk)
            remaining -= len(chunk)
    return out, read


@dataclass
class SideStepResult:
    matched: bool
    file_checked: Optional[str]
    bytes_read: int
    divergence_known: bool
    divergence_event_appended: bool
    reason: str
    wrapped: bool = False
    sealed_count: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def is_divergence_known(side_path: Path | str) -> bool:
    """True only when local side-current state records a known prefix divergence."""
    doc = _load_json(Path(side_path))
    if doc is None:
        return False
    if doc.get("side_current_version") != SIDE_CURRENT_VERSION:
        return False
    if doc.get("self_sha256") != _self_hash(doc):
        # tampered local state: treat as known divergence (fail-closed for gear)
        return True
    return bool(doc.get("divergence_known"))


class SideCurrent:
    """Round-robin single-file sealed-prefix checker. Off the live append/decide path."""

    def __init__(
        self,
        base_path: Path | str,
        seg_dir: Path | str,
        audit_checkpoint: Path | str,
        side_state_path: Path | str | None = None,
        *,
        appender: Any = None,
        block_size: int = DEFAULT_BLOCK_SIZE,
        gear_source_label: str = "api",
    ):
        self.base = Path(base_path)
        self.seg_dir = Path(seg_dir)
        self.audit_ckpt = Path(audit_checkpoint)
        self.side_path = Path(side_state_path) if side_state_path else default_side_path(self.audit_ckpt)
        self.appender = appender
        self.block_size = int(block_size)
        self.gear_source_label = gear_source_label

    # ------------------------------------------------------------------ state
    def _empty_state(self) -> dict:
        return {
            "side_current_version": SIDE_CURRENT_VERSION,
            "next_name": None,
            "divergence_known": False,
            "divergence": None,
            "steps_done": 0,
            "last_checked": None,
            "last_bytes_read": 0,
            "last_reason": "init",
        }

    def _load_state(self) -> dict:
        doc = _load_json(self.side_path)
        if doc is None:
            return self._empty_state()
        if doc.get("side_current_version") != SIDE_CURRENT_VERSION:
            return self._empty_state()
        if doc.get("self_sha256") != _self_hash(doc):
            # local state untrustworthy: keep divergence sticky if claimed, else reset cursor
            st = self._empty_state()
            if doc.get("divergence_known"):
                st["divergence_known"] = True
                st["divergence"] = {
                    "reason": "side_state_self_hash_mismatch",
                    "detected_at": time.time(),
                }
            return st
        return doc

    def _save_state(self, doc: dict) -> None:
        body = {k: v for k, v in doc.items() if k != "self_sha256"}
        body["self_sha256"] = _self_hash(body)
        _save_json_atomic(self.side_path, body)

    def divergence_known(self) -> bool:
        return is_divergence_known(self.side_path)

    # ------------------------------------------------------------------ sealed list
    def _audit_files(self) -> tuple[Optional[dict], list[tuple[str, Path, dict]]]:
        ck = _load_json(self.audit_ckpt)
        if ck is None or ck.get("version") != CHECKPOINT_VERSION:
            return None, []
        if not ck.get("verified_ok", False):
            return ck, []
        files_ck = ck.get("files", {}) or {}
        sources = [("base", self.base)] + [(p.name, p) for p in segment_paths(self.seg_dir)]
        sealed: list[tuple[str, Path, dict]] = []
        for name, path in sources:
            meta = files_ck.get(name)
            if meta is None:
                continue
            off = int(meta.get("offset") or 0)
            if off <= 0:
                continue
            sealed.append((name, path, meta))
        return ck, sealed

    def _pick(self, sealed: list[tuple[str, Path, dict]], next_name: Optional[str]):
        if not sealed:
            return None, 0, False
        names = [n for n, _, _ in sealed]
        if next_name in names:
            idx = names.index(next_name)
        else:
            idx = 0
        wrapped = next_name is not None and next_name not in names
        # also treat wrap when advancing past end is handled by caller
        return sealed[idx], idx, wrapped

    # ------------------------------------------------------------------ verify one
    def _verify_one(self, name: str, path: Path, meta: dict) -> tuple[bool, str, int]:
        """Return (ok, reason, bytes_read). Reads only this file's sealed prefix."""
        ident = _identity(path)
        if ident is None:
            return False, f"file_missing:{name}", 0
        if ident["dev"] != meta.get("dev") or ident["ino"] != meta.get("ino"):
            return False, f"inode_changed:{name}", 0
        upto = int(meta.get("offset") or 0)
        if ident["size"] < upto:
            return False, f"file_shrank:{name}", 0
        # Prefer MMR when present (same sealed length); else block hashes.
        mmr = meta.get("mmr")
        if isinstance(mmr, dict) and mmr.get("root"):
            from merkle_prefix import verify_mmr, _Counter
            counter = _Counter()
            ok, why = verify_mmr(path, mmr, counter)
            return ok, (why if ok else f"{why}:{name}"), counter.bytes_read
        if meta.get("fp_scheme") != "blocks":
            return False, f"fingerprint_scheme:{name}", 0
        bs = int(meta.get("block_size") or self.block_size)
        stored = list(meta.get("block_hashes") or [])
        fresh, nread = _block_hashes_counted(path, upto, bs)
        if fresh != stored:
            return False, f"prefix_changed:{name}", nread
        return True, "ok", nread

    def _record_divergence(self, state: dict, name: str, reason: str, bytes_read: int) -> bool:
        """Mark local divergence; try to append PREFIX_DIVERGENCE. Return whether appended."""
        state["divergence_known"] = True
        detail = {
            "file": name,
            "reason": reason,
            "detected_at": time.time(),
            "bytes_read": bytes_read,
        }
        appended = False
        if self.appender is not None and not (state.get("divergence") or {}).get("chain_event_id"):
            event = {
                "event_type": PREFIX_DIVERGENCE,
                "actor": "side_current",
                "details": {
                    "file": name,
                    "reason": reason,
                    "side": "side_current",
                },
            }
            try:
                res = self.appender.append(event, memory_gear_source=self.gear_source_label)
                detail["chain_event_id"] = res.event.get("event_id")
                detail["chain_hash"] = res.event.get("hash")
                appended = True
            except Exception as exc:
                detail["append_error"] = f"{type(exc).__name__}: {exc}"
        elif self.appender is None:
            detail["append_error"] = "no_appender"
        # keep earlier chain_event_id if already reported
        prev = state.get("divergence") if isinstance(state.get("divergence"), dict) else None
        if prev and prev.get("chain_event_id") and not detail.get("chain_event_id"):
            detail["chain_event_id"] = prev["chain_event_id"]
            detail["chain_hash"] = prev.get("chain_hash")
            appended = True
        state["divergence"] = detail
        return appended

    # ------------------------------------------------------------------ step
    def step(self) -> SideStepResult:
        state = self._load_state()
        ck, sealed = self._audit_files()
        if ck is None:
            state["last_reason"] = "audit_checkpoint_missing_or_invalid"
            self._save_state(state)
            return SideStepResult(
                matched=False, file_checked=None, bytes_read=0,
                divergence_known=bool(state.get("divergence_known")),
                divergence_event_appended=False,
                reason="audit_checkpoint_missing_or_invalid",
                sealed_count=0,
            )
        if not sealed:
            state["last_reason"] = "no_sealed_files"
            self._save_state(state)
            return SideStepResult(
                matched=True, file_checked=None, bytes_read=0,
                divergence_known=bool(state.get("divergence_known")),
                divergence_event_appended=False,
                reason="no_sealed_files",
                sealed_count=0,
            )

        picked, idx, name_missing = self._pick(sealed, state.get("next_name"))
        assert picked is not None
        name, path, meta = picked
        ok, reason, nread = self._verify_one(name, path, meta)

        appended = False
        if not ok:
            appended = self._record_divergence(state, name, reason, nread)

        next_idx = (idx + 1) % len(sealed)
        wrapped = next_idx == 0
        state["next_name"] = sealed[next_idx][0]
        state["steps_done"] = int(state.get("steps_done") or 0) + 1
        state["last_checked"] = name
        state["last_bytes_read"] = nread
        state["last_reason"] = reason
        self._save_state(state)

        return SideStepResult(
            matched=ok,
            file_checked=name,
            bytes_read=nread,
            divergence_known=bool(state.get("divergence_known")),
            divergence_event_appended=appended,
            reason=reason,
            wrapped=wrapped or name_missing,
            sealed_count=len(sealed),
        )
