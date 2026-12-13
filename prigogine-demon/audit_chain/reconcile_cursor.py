"""Slice 15: resumable cursor for tick reconciliation (read-only w.r.t. the audit chain).

Separate reconcile checkpoint (NOT in the audit chain) stores:
  positions        per file byte offset scanned up to (event boundary)
  last_hash        hash of the last scanned event (prev_hash anchor for the next run)
  pending_auth     allowed AUTH_DECISION without WORK_DONE
  pending_poll     WORK_DONE without POLL_OK
  orphan_results   results linking to unknown auth
  events_scanned   cumulative
  binding          per file: dev, ino, scanned offset, block hashes of [0, scanned offset)
                   + audit checkpoint prev_hash/total at save time (informational)
  self_sha256      sha256 of canonical JSON of all fields above

Verification on resume (all must hold, else trusted=False and full rescan):
  1. self_sha256 matches (detects edits to the reconcile checkpoint itself)
  2. audit checkpoint valid (present, v2, verified_ok) and its verified prefix block
     hashes match disk (same check as slice 14)
  3. for each file: same dev/ino, scanned offset <= audit verified offset,
     and block hashes of [0, scanned offset) recomputed from disk equal the stored binding
  => the bytes already scanned are proven unchanged, so the stored pending lists are
     still valid and only the new verified bytes are scanned.

Slice 21 (Prigogine): on known side-current prefix divergence, or when the local
reconcile checkpoint itself is suspicious (self-hash / binding failure), discard
the reconcile checkpoint and full-rescan from the stream. Never append reconcile
hashes into the audit chain — the cursor is a disposable local cache.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Optional

from streaming_chain import (
    CHECKPOINT_VERSION,
    GENESIS,
    _block_hashes,
    _blocks_match,
    _identity,
    iter_base_events,
    iter_segment_events,
    segment_paths,
    self_hash_status,
)
from tick_reconcile import AUTH, WORK, POLL, ReconcileResult, _untrust
from side_current import default_side_path, is_divergence_known
from streaming_chain import PREFIX_DIVERGENCE_SEEN_KEY

RECONCILE_VERSION = 1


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
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _key(eid, h) -> str:
    return f"{eid}/{h}"


class ResumableReconciler:
    def __init__(self, base_path, seg_dir, audit_checkpoint, reconcile_checkpoint, *,
                 block_size: int = 1 << 20, max_pending: int = 100_000,
                 side_path=None):
        self.base = Path(base_path)
        self.seg_dir = Path(seg_dir)
        self.audit_ckpt = Path(audit_checkpoint)
        self.rc_ckpt = Path(reconcile_checkpoint)
        self.block_size = int(block_size)
        self.max_pending = int(max_pending)
        self.side_path = Path(side_path) if side_path else default_side_path(self.audit_ckpt)

    # ------------------------------------------------------------------ audit checkpoint
    def _audit_limits(self, res: ReconcileResult):
        ck = _load_json(self.audit_ckpt)
        if ck is None:
            _untrust(res, "audit_checkpoint_missing_or_unreadable")
            return None, []
        if ck.get("version") != CHECKPOINT_VERSION:
            _untrust(res, "audit_checkpoint_version_mismatch")
            return None, []
        if not ck.get("verified_ok", False):
            _untrust(res, "audit_checkpoint_records_failed_verification")
            return None, []
        sources = [("base", self.base)] + [(p.name, p) for p in segment_paths(self.seg_dir)]
        files_ck = ck.get("files", {})
        known = {n for n, _ in sources}
        for n in files_ck:
            if n not in known:
                _untrust(res, f"checkpoint_file_missing:{n}")
        limits = {}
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
            if m.get("fp_scheme") != "blocks" or int(m.get("block_size") or 0) != self.block_size:
                _untrust(res, f"fingerprint_scheme:{n}")
            elif not _blocks_match(p, int(m["offset"]), m.get("block_hashes") or [], self.block_size):
                _untrust(res, f"prefix_changed:{n}")
            limits[n] = int(m["offset"])
            if n == "base":
                if ident["size"] != int(m["size_at_verify"]):
                    res.unverified_suffix_bytes[n] = ident["size"] - int(m["size_at_verify"])
            elif ident["size"] > int(m["offset"]):
                res.unverified_suffix_bytes[n] = ident["size"] - int(m["offset"])
        return (ck, sources, limits)

    # ------------------------------------------------------------------ reconcile checkpoint
    def _load_reconcile(self, sources, limits) -> tuple[Optional[dict], Optional[str]]:
        if not self.rc_ckpt.exists():
            return None, "reconcile_checkpoint_absent"
        rc = _load_json(self.rc_ckpt)
        if rc is None:
            return None, "reconcile_checkpoint_unreadable"
        if rc.get("reconcile_version") != RECONCILE_VERSION:
            return None, "reconcile_checkpoint_version"
        if rc.get("self_sha256") != _self_hash(rc):
            return None, "reconcile_checkpoint_self_hash_mismatch"
        binding = rc.get("binding", {})
        positions = rc.get("positions", {})
        paths = dict(sources)
        for n, b in binding.items():
            p = paths.get(n)
            if p is None or not p.exists():
                return None, f"reconcile_binding_file_missing:{n}"
            ident = _identity(p)
            if ident["dev"] != b["dev"] or ident["ino"] != b["ino"]:
                return None, f"reconcile_binding_inode_changed:{n}"
            off = int(positions.get(n, 0))
            if off != int(b["offset"]):
                return None, f"reconcile_position_binding_mismatch:{n}"
            if n not in limits or off > limits[n]:
                return None, f"reconcile_position_beyond_verified:{n}"
            if _block_hashes(p, off, self.block_size) != list(b["block_hashes"]):
                return None, f"reconcile_binding_prefix_changed:{n}"
        for n in positions:
            if n not in binding:
                return None, f"reconcile_position_unbound:{n}"
        return rc, None

    # ------------------------------------------------------------------ discard
    def discard_checkpoint(self, reason: str = "discarded") -> bool:
        """Drop the local reconcile cursor (disposable cache). Does not touch the audit chain."""
        existed = self.rc_ckpt.exists()
        if existed:
            try:
                self.rc_ckpt.unlink()
            except OSError:
                return False
        return existed

    # ------------------------------------------------------------------ run
    def run(self) -> ReconcileResult:
        res = ReconcileResult()
        audit = self._audit_limits(res)
        if audit[0] is None:
            return res
        ck, sources, limits = audit
        if not res.trusted:
            # audit prefix itself not trustworthy: discard disposable cursor, do not scan
            res.discarded_reconcile = self.discard_checkpoint("audit_untrusted")  # type: ignore[attr-defined]
            return res

        # Slice 21: known prefix divergence -> discard disposable reconcile cache, full rescan.
        # Slice 22: the sticky audit-checkpoint flag counts too (side file is discardable).
        if is_divergence_known(self.side_path) or bool(ck.get(PREFIX_DIVERGENCE_SEEN_KEY)):
            self.discard_checkpoint("prefix_divergence")
            res.rescan = True  # type: ignore[attr-defined]
            res.discarded_reconcile = True  # type: ignore[attr-defined]
            _untrust(res, "prefix_divergence_discard_reconcile")
            # Still full-rescan so forged/stale pending lists are rebuilt from the stream.
            # trusted stays False because the prefix is known-divergent; lists are best-effort.
            rc, why = None, "prefix_divergence"
        else:
            rc, why = self._load_reconcile(sources, limits)
        resumed = rc is not None
        res.started_from_reconcile_checkpoint = resumed  # type: ignore[attr-defined]
        if not resumed and why not in (None, "reconcile_checkpoint_absent", "prefix_divergence"):
            # suspicious local cursor: discard it, full rescan
            self.discard_checkpoint(why or "suspicious")
            res.discarded_reconcile = True  # type: ignore[attr-defined]
            _untrust(res, why)  # cannot verify cursor -> full rescan, not trusted as complete
            res.rescan = True  # type: ignore[attr-defined]
        elif not resumed and why == "prefix_divergence":
            res.rescan = True  # type: ignore[attr-defined]

        positions = dict(rc.get("positions", {})) if resumed else {}
        prev_hash = rc.get("last_hash", GENESIS) if resumed else GENESIS
        pending_auth = {_key(r["auth_event_id"], r["auth_hash"]): r for r in (rc.get("pending_auth", []) if resumed else [])}
        pending_poll = {_key(r["auth_event_id"], r["auth_hash"]): r for r in (rc.get("pending_poll", []) if resumed else [])}
        orphans = list(rc.get("orphan_results", [])) if resumed else []
        cumulative = int(rc.get("events_scanned", 0)) if resumed else 0
        new_positions = dict(positions)

        stop = False
        for n, p in sources:
            if n not in limits or not p.exists():
                continue
            limit = limits[n]
            start = int(positions.get(n, 0))
            if start > limit:
                _untrust(res, f"reconcile_position_beyond_verified:{n}")
                break
            it = iter_base_events(p, start) if n == "base" else iter_segment_events(p, start)
            last_off = start
            for ev, s_off, e_off in it:
                if e_off > limit:
                    break
                status = self_hash_status(ev)
                if status not in ("ok", "legacy_termination_exempt"):
                    _untrust(res, f"self_hash_{status}:{n}:{ev.get('event_id')}")
                    stop = True
                    break
                if ev.get("prev_hash") != prev_hash:
                    _untrust(res, f"prev_hash_mismatch:{n}:{ev.get('event_id')}")
                    stop = True
                    break
                prev_hash = ev.get("hash")
                res.events_scanned += 1
                et = ev.get("event_type")
                det = ev.get("details") if isinstance(ev.get("details"), dict) else {}
                if et == AUTH:
                    if det.get("policy_allowed") is True:
                        k = _key(ev.get("event_id"), ev.get("hash"))
                        pending_auth[k] = {
                            "auth_event_id": ev.get("event_id"), "auth_hash": ev.get("hash"),
                            "action": det.get("action"), "server_gear": det.get("server_gear"),
                            "source": n, "byte_offset": s_off,
                        }
                elif et in (WORK, POLL):
                    k = _key(det.get("auth_event_id"), det.get("auth_hash"))
                    if et == WORK:
                        if k in pending_auth:
                            rec = pending_auth.pop(k)
                            rec["work_event_id"] = ev.get("event_id")
                            pending_poll[k] = rec
                        else:
                            orphans.append({"type": WORK, "event_id": ev.get("event_id"),
                                            "auth_event_id": det.get("auth_event_id")})
                    else:
                        if k in pending_poll:
                            pending_poll.pop(k)
                        else:
                            orphans.append({"type": POLL, "event_id": ev.get("event_id"),
                                            "auth_event_id": det.get("auth_event_id")})
                last_off = e_off
                if len(pending_auth) + len(pending_poll) > self.max_pending:
                    _untrust(res, "pending_overflow")
                    stop = True
                    break
            new_positions[n] = last_off
            if stop:
                break

        res.incomplete_work = sorted(pending_auth.values(), key=lambda r: r["auth_event_id"] or 0)
        res.work_without_poll = sorted(pending_poll.values(), key=lambda r: r["auth_event_id"] or 0)
        res.orphan_results = orphans

        if res.trusted and not stop:
            binding = {}
            for n, p in sources:
                if n not in new_positions:
                    continue
                ident = _identity(p)
                off = int(new_positions[n])
                binding[n] = {"dev": ident["dev"], "ino": ident["ino"], "offset": off,
                              "block_hashes": _block_hashes(p, off, self.block_size)}
            doc = {
                "reconcile_version": RECONCILE_VERSION,
                "positions": new_positions,
                "last_hash": prev_hash,
                "pending_auth": res.incomplete_work,
                "pending_poll": res.work_without_poll,
                "orphan_results": orphans,
                "events_scanned": cumulative + res.events_scanned,
                "binding": binding,
                "audit_checkpoint_prev_hash": ck.get("prev_hash"),
                "audit_checkpoint_total": ck.get("total_verified"),
            }
            doc["self_sha256"] = _self_hash(doc)
            self.rc_ckpt.parent.mkdir(parents=True, exist_ok=True)
            _save_json_atomic(self.rc_ckpt, doc)
            res.reconcile_checkpoint_saved = True  # type: ignore[attr-defined]
        return res
