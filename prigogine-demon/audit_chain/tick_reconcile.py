"""Slice 14: read-only tick reconciliation over the segmented audit chain.

Lists AUTH_DECISION events whose policy allowed the action but which have no
matching WORK_DONE (linked by details.auth_event_id AND details.auth_hash).
Separately lists ticks whose WORK_DONE has no matching POLL_OK.

Read-only: files are opened 'rb' only; nothing is written (no checkpoint update).

Scope / trust:
- Only events that the streaming checkpoint has already verified are scanned
  (per-file checkpoint offset). Bytes after the checkpoint (a suffix not yet
  verified) are reported as `unverified_suffix_bytes` and not interpreted.
- The checkpoint itself must be present, version-current and verified_ok, and each
  file must match it (same inode, not shrunk, block hashes of the verified prefix
  unchanged). Otherwise the result is `trusted=False` and lists are not evidence
  of completeness (fail-closed).
- Scanned events are re-checked for self-hash and prev_hash linkage; any failure
  -> trusted=False.

Bounded memory: streams events; keeps only pending ticks (allowed auths without
WORK_DONE, work without POLL_OK), capped by max_pending. If the cap is exceeded the
result is trusted=False with reason pending_overflow.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from streaming_chain import (
    CHECKPOINT_VERSION,
    GENESIS,
    _blocks_match,
    _identity,
    iter_base_events,
    iter_segment_events,
    segment_paths,
    self_hash_status,
)

AUTH = "AUTH_DECISION"
WORK = "WORK_DONE"
POLL = "POLL_OK"


@dataclass
class ReconcileResult:
    trusted: bool = True
    reasons: list = field(default_factory=list)
    events_scanned: int = 0
    incomplete_work: list = field(default_factory=list)      # allowed auth, no WORK_DONE
    work_without_poll: list = field(default_factory=list)    # WORK_DONE, no POLL_OK
    orphan_results: list = field(default_factory=list)       # result linking to unknown/denied auth
    unverified_suffix_bytes: dict = field(default_factory=dict)
    pending_peak: int = 0

    def as_dict(self) -> dict:
        return {
            "trusted": self.trusted,
            "reasons": self.reasons,
            "events_scanned": self.events_scanned,
            "incomplete_work": self.incomplete_work,
            "work_without_poll": self.work_without_poll,
            "orphan_results": self.orphan_results,
            "unverified_suffix_bytes": self.unverified_suffix_bytes,
            "pending_peak": self.pending_peak,
        }


def _untrust(res: ReconcileResult, why: str) -> None:
    res.trusted = False
    if why not in res.reasons:
        res.reasons.append(why)


def _load_ckpt(path: Path) -> Optional[dict]:
    try:
        c = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return c if isinstance(c, dict) else None


def reconcile_ticks(base_path, seg_dir, checkpoint_path, *, block_size: int = 1 << 20,
                    max_pending: int = 100_000) -> ReconcileResult:
    res = ReconcileResult()
    base = Path(base_path)
    seg_dir = Path(seg_dir)
    ck = _load_ckpt(Path(checkpoint_path))
    if ck is None:
        _untrust(res, "checkpoint_missing_or_unreadable")
        return res
    if ck.get("version") != CHECKPOINT_VERSION:
        _untrust(res, "checkpoint_version_mismatch")
        return res
    if not ck.get("verified_ok", False):
        _untrust(res, "checkpoint_records_failed_verification")
        return res

    sources = [("base", base)] + [(p.name, p) for p in segment_paths(seg_dir)]
    files_ck = ck.get("files", {})
    known = {n for n, _ in sources}
    for n in files_ck:
        if n not in known:
            _untrust(res, f"checkpoint_file_missing:{n}")

    limits: dict[str, int] = {}
    for n, p in sources:
        m = files_ck.get(n)
        ident = _identity(p)
        if m is None:
            if ident is not None and ident["size"] > 0 and n != "base":
                res.unverified_suffix_bytes[n] = ident["size"]
            continue
        if ident is None:
            _untrust(res, f"file_missing:{n}")
            continue
        if ident["dev"] != m["dev"] or ident["ino"] != m["ino"]:
            _untrust(res, f"inode_changed:{n}")
        if ident["size"] < m["size_at_verify"]:
            _untrust(res, f"file_shrank:{n}")
        if m.get("fp_scheme") != "blocks" or int(m.get("block_size") or 0) != block_size:
            _untrust(res, f"fingerprint_scheme:{n}")
        elif not _blocks_match(p, int(m["offset"]), m.get("block_hashes") or [], block_size):
            _untrust(res, f"prefix_changed:{n}")
        limits[n] = int(m["offset"])
        if n == "base":
            if ident["size"] != int(m["size_at_verify"]):
                res.unverified_suffix_bytes[n] = ident["size"] - int(m["size_at_verify"])
        elif ident["size"] > int(m["offset"]):
            res.unverified_suffix_bytes[n] = ident["size"] - int(m["offset"])

    # pending allowed auths: (event_id, hash) -> record
    pending_auth: dict[tuple, dict] = {}
    # auths that got WORK_DONE but not POLL_OK: key auth -> record
    pending_poll: dict[tuple, dict] = {}
    prev_hash = GENESIS

    for n, p in sources:
        if n not in limits or not p.exists():
            continue
        limit = limits[n]
        it = iter_base_events(p, 0) if n == "base" else iter_segment_events(p, 0)
        for ev, s_off, e_off in it:
            if e_off > limit:
                break  # beyond verified prefix
            status = self_hash_status(ev)
            if status not in ("ok", "legacy_termination_exempt"):
                _untrust(res, f"self_hash_{status}:{n}:{ev.get('event_id')}")
                return res
            if ev.get("prev_hash") != prev_hash:
                _untrust(res, f"prev_hash_mismatch:{n}:{ev.get('event_id')}")
                return res
            prev_hash = ev.get("hash")
            res.events_scanned += 1
            et = ev.get("event_type")
            det = ev.get("details") if isinstance(ev.get("details"), dict) else {}
            if et == AUTH:
                key = (ev.get("event_id"), ev.get("hash"))
                if det.get("policy_allowed") is True:
                    pending_auth[key] = {
                        "auth_event_id": ev.get("event_id"), "auth_hash": ev.get("hash"),
                        "action": det.get("action"), "server_gear": det.get("server_gear"),
                        "source": n, "byte_offset": s_off,
                    }
            elif et in (WORK, POLL):
                key = (det.get("auth_event_id"), det.get("auth_hash"))
                if et == WORK:
                    if key in pending_auth:
                        rec = pending_auth.pop(key)
                        rec["work_event_id"] = ev.get("event_id")
                        pending_poll[key] = rec
                    else:
                        res.orphan_results.append({"type": WORK, "event_id": ev.get("event_id"),
                                                   "auth_event_id": key[0],
                                                   })
                else:
                    if key in pending_poll:
                        pending_poll.pop(key)
                    else:
                        res.orphan_results.append({"type": POLL, "event_id": ev.get("event_id"),
                                                   "auth_event_id": key[0]})
            if len(pending_auth) + len(pending_poll) > max_pending:
                _untrust(res, "pending_overflow")
                break
            res.pending_peak = max(res.pending_peak, len(pending_auth) + len(pending_poll))

    res.incomplete_work = sorted(pending_auth.values(), key=lambda r: r["auth_event_id"] or 0)
    res.work_without_poll = sorted(pending_poll.values(), key=lambda r: r["auth_event_id"] or 0)
    return res
