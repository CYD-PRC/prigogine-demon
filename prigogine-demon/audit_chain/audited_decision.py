"""Slice 8: body-kernel gear decision -> incremental audit append (prototype, box only).

Rules:
- Server-side gear is the only authority (prigogine.gears.decide_authorization).
- claimed_gear is recorded in the audit event, never authorizes.
- Unknown/invalid server gear -> deny; never default LET_GO (4).
- Each decision appends exactly one audit event through incremental_append.
- If the audit append fails for ANY reason (tail unverifiable, checkpoint bad,
  race, IO error), the returned decision is DENY, even if the gear policy allowed.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Iterator, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (str(HERE), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from prigogine.gears import decide_authorization, GEAR_NAMES, _parse_gear  # noqa: E402
from incremental_append import IncrementalAppender, read_base_tail_meta, _stat_sig  # noqa: E402
from streaming_chain import segment_paths, self_hash_status, GENESIS  # noqa: E402
from side_current import default_side_path, is_divergence_known  # noqa: E402
from streaming_chain import PREFIX_DIVERGENCE_SEEN_KEY  # noqa: E402

AUDIT_EVENT_TYPE = "AUTH_DECISION"


@dataclass(frozen=True)
class AuditedDecision:
    allowed: bool
    reason: str
    policy_allowed: bool
    policy_reason: str
    server_gear: Optional[int]
    claimed_gear: Optional[int]
    required_gear: Optional[int]
    audit_recorded: bool
    audit_event_id: Optional[int] = None
    audit_hash: Optional[str] = None
    audit_error: Optional[str] = None

    def as_dict(self) -> dict:
        return asdict(self)


def chain_server_gear(ck: dict) -> tuple[Optional[int], str]:
    """Server-side gear derived from the *verified* audit-chain checkpoint.

    Fail-closed: only gear_status == 'from_chain' with a strictly parsed gear in 1..5
    is accepted. Anything else (unknown, unknown_gear_in_chain, invalid value) -> None,
    which decide_authorization turns into a deny. Never defaults to LET_GO (4).
    """
    status = ck.get("gear_status", "unknown")
    if status != "from_chain":
        return None, f"chain_gear_status:{status}"
    gear = _parse_gear(ck.get("derived_gear"))
    if gear is None:
        return None, "chain_gear_invalid"
    return gear, "from_chain"


@dataclass(frozen=True)
class TopLevelGear:
    gear: Optional[int]
    status: str          # ok | missing | unreadable | illegal
    source: str          # segment_state | base_tail | none


def read_top_level_current_gear(appender: "IncrementalAppender", *,
                                segmented: Optional[bool] = None,
                                max_state_bytes: int = 1 << 20) -> TopLevelGear:
    """A's top-level current_gear, read with bounded IO (no chain load).

    Mirrors A _load_events (audit/state_machine.py:863-885): base top-level keys first,
    then, in segmented mode (default on, state_machine.py:29-30), audit-segments/state.json
    overlays keys it contains (_sync_segment_state 197-206).
    Fail-closed differences: A defaults a missing current_gear to 1
    (data.get("current_gear", 1)); here missing/unreadable/illegal -> gear None.
    """
    if segmented is None:
        segmented = appender.seg_dir.exists()
    value: Any = None
    present = False
    source = "none"
    if appender.base.exists():
        try:
            meta = read_base_tail_meta(appender.base)
        except Exception:
            meta = None
        if meta is None:
            # base tail not parseable in the bounded window. Only a valid segment
            # state.json (segmented mode) may still supply current_gear; otherwise unknown.
            if not (segmented and appender.seg_state.exists()):
                return TopLevelGear(None, "unreadable", "base_tail")
            meta = {}
        if "current_gear" in meta:
            value, present, source = meta["current_gear"], True, "base_tail"
    elif not segmented:
        return TopLevelGear(None, "missing", "none")
    if segmented and appender.seg_state.exists():
        try:
            size = appender.seg_state.stat().st_size
            if size > max_state_bytes:
                return TopLevelGear(None, "unreadable", "segment_state")
            v = json.loads(appender.seg_state.read_text(encoding="utf-8"))
        except Exception:
            return TopLevelGear(None, "unreadable", "segment_state")
        if not isinstance(v, dict):
            return TopLevelGear(None, "unreadable", "segment_state")
        if "current_gear" in v:
            value, present, source = v["current_gear"], True, "segment_state"
    if not present:
        return TopLevelGear(None, "missing", source)
    gear = _parse_gear(value)
    if gear is None:
        return TopLevelGear(None, "illegal", source)
    return TopLevelGear(gear, "ok", source)


def cross_checked_server_gear(ck: dict, top: TopLevelGear, *,
                                 side_path: Optional[Path] = None) -> tuple[Optional[int], str]:
    """Server gear only when chain-derived gear and A's top-level current_gear agree.

    Slice 21: if the side-current has recorded a prefix divergence, gear is unknown
    (fail-closed). Body is not fenced; history is not rolled back.
    Slice 22: the audit checkpoint carries a sticky `prefix_divergence_seen` flag set
    when incremental append / streaming verify read a PREFIX_DIVERGENCE event. Either
    source alone makes the gear unknown. The local side-current file is a discardable
    scan cursor; deleting it cannot clear the checkpoint flag. Only the small
    checkpoint dict already loaded by the caller is consulted (no prefix scan).
    """
    if bool(ck.get(PREFIX_DIVERGENCE_SEEN_KEY)):
        return None, "prefix_divergence"
    if side_path is not None and is_divergence_known(side_path):
        return None, "prefix_divergence"
    chain_gear, chain_origin = chain_server_gear(ck)
    if chain_gear is None:
        return None, chain_origin
    if top.gear is None:
        return None, f"top_level_{top.status}:{top.source}"
    if top.gear != chain_gear:
        return None, f"gear_mismatch:chain={chain_gear},top={top.gear}:{top.source}"
    return chain_gear, f"cross_checked:{top.source}"


class AuditedGearDecider:
    def __init__(self, appender: IncrementalAppender, *, gear_source_label: str = "api",
                 segmented: Optional[bool] = None,
                 side_path: Optional[Path] = None):
        self.appender = appender
        self.gear_source_label = gear_source_label
        self.segmented = segmented
        # slice 21: side-current state (default beside audit checkpoint)
        self.side_path = Path(side_path) if side_path else default_side_path(appender.ckpt)

    def decide(self, *, server_gear: Any, action: str, claimed_gear: Any = None,
               body_id: str = "prototype") -> AuditedDecision:
        """Slice 26: the caller-supplied server_gear is recorded as a *claim* only.

        Authorization goes through exactly the same locked cross-check as
        decide_from_chain (chain-derived GEAR_SWITCH gear == top-level current_gear,
        no known prefix divergence). A caller passing 4 does not authorize; if the
        cross-check cannot establish the gear, it is unknown and the decision denies.
        The caller's value is written into the AUTH_DECISION details as
        caller_server_gear_raw / caller_server_gear_is_claim=True.
        """
        return self._decide_cross_checked(action=action, claimed_gear=claimed_gear,
                                          body_id=body_id, caller_server_gear=server_gear,
                                          record_caller_claim=True)

    def decide_from_chain(self, *, action: str, claimed_gear: Any = None,
                          body_id: str = "prototype",
                          item_id: Any = None,
                          item_scope: Optional[str] = None) -> AuditedDecision:
        """Slice 9: server_gear comes from the verified chain checkpoint's derived_gear,
        read inside the appender's flock (event_builder), so no gear change can land
        between reading the gear and writing the decision."""
        return self._decide_cross_checked(action=action, claimed_gear=claimed_gear,
                                          body_id=body_id, item_id=item_id,
                                          item_scope=item_scope)

    def _decide_cross_checked(self, *, action: str, claimed_gear: Any, body_id: str,
                              caller_server_gear: Any = None,
                              record_caller_claim: bool = False,
                              item_id: Any = None,
                              item_scope: Optional[str] = None) -> AuditedDecision:
        holder: dict = {}

        def build(ck: dict) -> dict:
            # slice 11: cross-check chain-derived gear with A's top-level current_gear,
            # both read while holding the appender's flock.
            top = read_top_level_current_gear(self.appender, segmented=self.segmented)
            gear, origin = cross_checked_server_gear(ck, top, side_path=self.side_path)
            policy = decide_authorization(server_gear=gear, action=action,
                                          claimed_gear=claimed_gear)
            holder["policy"] = policy
            ev = self._event(policy, action, claimed_gear, body_id, gear_origin=origin)
            if item_id is not None:
                # slice 35: which work item this decision is about, so a later reader
                # can tell "decided" from "never decided" (a new field on new events
                # only; existing events are never rewritten).
                ev["details"]["item_id"] = item_id
            elif item_scope is not None:
                # slice 36: an item with no peer work id (a sender-local item) says so,
                # so a reader can tell it from a legacy decision that carries no
                # attribution at all (events before slice 35 have neither field).
                ev["details"]["item_scope"] = str(item_scope)
            if record_caller_claim:
                ev["details"]["caller_server_gear_raw"] = _safe_repr(caller_server_gear)
                ev["details"]["caller_server_gear_is_claim"] = True
            return ev

        try:
            res = self.appender.append(None, memory_gear_source=self.gear_source_label,
                                       event_builder=build)
        except Exception as exc:
            policy = holder.get("policy") or decide_authorization(
                server_gear=None, action=action, claimed_gear=claimed_gear)
            return self._failed(policy, exc)
        return self._recorded(holder["policy"], res)

    @staticmethod
    def _event(policy, action, claimed_gear, body_id, gear_origin) -> dict:
        return {
            "event_type": AUDIT_EVENT_TYPE,
            "actor": body_id,
            "details": {
                "server_gear_origin": gear_origin,
                "action": action,
                "policy_allowed": policy.allowed,
                "policy_reason": policy.reason,
                "server_gear": policy.server_gear,
                "server_gear_name": GEAR_NAMES.get(policy.server_gear) if policy.server_gear else None,
                # raw claimed value recorded for visibility; parsed form separately
                "claimed_gear_raw": _safe_repr(claimed_gear),
                "claimed_gear": policy.claimed_gear,
                "required_gear": policy.required_gear,
                "decision_layer": policy.decision_layer,
            },
        }

    @staticmethod
    def _failed(policy, exc) -> AuditedDecision:
        return AuditedDecision(
            allowed=False,
            reason=f"audit_append_failed:{type(exc).__name__}",
            policy_allowed=policy.allowed,
            policy_reason=policy.reason,
            server_gear=policy.server_gear,
            claimed_gear=policy.claimed_gear,
            required_gear=policy.required_gear,
            audit_recorded=False,
            audit_error=f"{type(exc).__name__}: {exc}",
        )

    @staticmethod
    def _recorded(policy, res) -> AuditedDecision:
        return AuditedDecision(
            allowed=policy.allowed,
            reason=policy.reason,
            policy_allowed=policy.allowed,
            policy_reason=policy.reason,
            server_gear=policy.server_gear,
            claimed_gear=policy.claimed_gear,
            required_gear=policy.required_gear,
            audit_recorded=True,
            audit_event_id=res.event.get("event_id"),
            audit_hash=res.event.get("hash"),
        )


def _safe_repr(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return repr(v)[:200]


WORK_DONE_EVENT_TYPE = "WORK_DONE"
POLL_OK_EVENT_TYPE = "POLL_OK"


@dataclass(frozen=True)
class AuditRecord:
    recorded: bool
    event_type: str
    event_id: Optional[int] = None
    event_hash: Optional[str] = None
    error: Optional[str] = None


def record_followup(appender: IncrementalAppender, event_type: str, details: dict, *,
                    body_id: str = "prototype", gear_source_label: str = "api") -> AuditRecord:
    """Append one non-decision event (WORK_DONE / POLL_OK) through incremental append.

    Same gates as decisions (tail anchor, checkpoint, gear_source, TOP-KEY, race guard).
    Any failure -> recorded=False; the caller must not claim success.
    """
    event = {"event_type": event_type, "actor": body_id, "details": dict(details)}
    try:
        res = appender.append(event, memory_gear_source=gear_source_label)
    except Exception as exc:
        return AuditRecord(False, event_type, error=f"{type(exc).__name__}: {exc}")
    return AuditRecord(True, event_type, res.event.get("event_id"), res.event.get("hash"))


def _observe_locked(appender: IncrementalAppender) -> tuple[Optional[int], str]:
    """Slice 17: read-only view of the cross-checked server gear (for display).

    Takes a shared flock on the append lock. Never writes: no audit event, no
    checkpoint update. Returns (gear or None, origin). None means unknown:
      - audit checkpoint missing / not v2 / verified_ok false
      - checkpoint file missing, inode changed, file shrank
      - bytes on disk after the checkpoint (unverified suffix; verifying it would
        require writing the checkpoint, so the display stays unknown)
      - tail anchor not ok
      - chain-derived gear unknown, top-level current_gear missing/unreadable/illegal,
        or the two disagree
    Never falls back to a default gear.
    """
    ck = appender._load_ckpt()
    if ck is None:
        return None, "audit_checkpoint_missing_or_invalid"
    if not ck.get("verified_ok", False):
        return None, "audit_checkpoint_records_failed_verification"
    files_ck = ck.get("files", {})
    sources = [("base", appender.base)] + [(p.name, p) for p in segment_paths(appender.seg_dir)]
    known = {n for n, _ in sources}
    for n in files_ck:
        if n not in known:
            return None, f"checkpoint_file_missing:{n}"
    for n, p in sources:
        m = files_ck.get(n)
        ident = _stat_sig(p)
        if m is None or ident is None:
            continue
        if ident[0] != m["dev"] or ident[1] != m["ino"]:
            return None, f"inode_changed:{n}"
        if ident[2] < m["size_at_verify"]:
            return None, f"file_shrank:{n}"
    tail, tail_src, _ = appender._locate_tail()
    if tail is not None:
        st = self_hash_status(tail)
        if st not in ("ok", "legacy_termination_exempt"):
            return None, f"tail_anchor_{st}"
        if tail.get("hash") != (ck.get("prev_hash") or GENESIS):
            return None, "unverified_suffix_or_tail_changed"
    if appender._unverified_suffix(ck, tail_src if tail is not None else ""):
        return None, "unverified_suffix"
    top = read_top_level_current_gear(appender)
    side = default_side_path(appender.ckpt)
    return cross_checked_server_gear(ck, top, side_path=side)


def _observe_snapshot(appender: IncrementalAppender) -> tuple:
    """Slice 19: stat signature of every file observe reads, plus the lock file."""
    paths = [appender.base, appender.ckpt, appender.seg_dir / "state.json"]
    paths += list(segment_paths(appender.seg_dir))
    paths += [appender.lock_path]
    sig = []
    for q in paths:
        try:
            st = os.stat(q)
            sig.append((str(q), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        except FileNotFoundError:
            sig.append((str(q), None))
    try:
        sig.append(("segdir", tuple(sorted(q.name for q in appender.seg_dir.iterdir()))))
    except FileNotFoundError:
        sig.append(("segdir", None))
    return tuple(sig)


def observe_cross_checked_gear(appender: IncrementalAppender) -> tuple[Optional[int], str]:
    """Slice 17/19: read-only view of the cross-checked server gear (for display).

    Slice 19: never creates <base>.lock. If the lock exists it is opened read-only and
    a shared flock is taken. If it does not exist, a stat snapshot of base, segments,
    checkpoint, state.json, seg dir listing and lock is taken before and after the
    read; any difference in files -> (None, "no_lock_snapshot_unstable"). If the lock
    appeared, the read is retried under a shared lock on it (at most 3 attempts). After
    a locked read, if the lock path no longer points to the locked inode ->
    (None, "lock_replaced_during_observe"). Exceptions -> (None, "observe_failed:...").
    Returns (gear or None, origin); None means unknown, never a default gear.
    """
    # Bounded retries: if the lock appears while we had none, switch to the locked path.
    try:
        for _attempt in range(3):
            try:
                fd = os.open(appender.lock_path, os.O_RDONLY)
            except FileNotFoundError:
                fd = None
            if fd is not None:
                with os.fdopen(fd, "rb") as lf:
                    fcntl.flock(lf, fcntl.LOCK_SH)
                    try:
                        fst = os.fstat(lf.fileno())
                        res = _observe_locked(appender)
                    finally:
                        fcntl.flock(lf, fcntl.LOCK_UN)
                try:
                    pst = os.stat(appender.lock_path)
                    same = (pst.st_dev, pst.st_ino) == (fst.st_dev, fst.st_ino)
                except FileNotFoundError:
                    same = False
                if not same:
                    return None, "lock_replaced_during_observe"
                return res
            before = _observe_snapshot(appender)
            res = _observe_locked(appender)
            if before != _observe_snapshot(appender):
                if appender.lock_path.exists():
                    continue  # lock appeared: retry under the shared lock
                return None, "no_lock_snapshot_unstable"
            if appender.lock_path.exists():
                continue
            return res
        return None, "no_lock_snapshot_unstable"
    except Exception as exc:
        return None, f"observe_failed:{type(exc).__name__}"


LEGACY_CLOCK_MARGIN_S = 300.0


def _audit_id(v: Any) -> Optional[int]:
    """An audit event id as int (audit ids are ints, ck_count + 1); None if not one."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def _legacy_candidate(ev: dict, d: dict, *, body_id: str, action: Optional[str],
                      since_ts: Optional[float]) -> bool:
    """Slice 36: could this item-less audit event be the (unrecognisable) record of
    the item being asked about?  Conservative: any doubt -> True.

    An event is *attributed* when it carries details.item_id (slice 35) or
    details.item_scope (slice 36); attributed events are never legacy. A legacy
    candidate must: be by this body (or have no readable actor/body_id), not
    contradict the item's action (when both are known), and not be provably older
    than the pull: its timestamp >= since_ts - LEGACY_CLOCK_MARGIN_S. A missing or
    unreadable timestamp, or an unknown pull time, cannot be bounded -> candidate.
    """
    if d.get("item_id") is not None or d.get("item_scope") is not None:
        return False
    who = ev.get("actor") if ev.get("event_type") == AUDIT_EVENT_TYPE else d.get("body_id")
    if who is not None and who != body_id:
        return False
    if action is not None and d.get("action") is not None and str(d.get("action")) != action:
        return False
    if since_ts is None:
        return True
    ts = ev.get("timestamp")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts != ts:
        return True
    return float(ts) >= float(since_ts) - LEGACY_CLOCK_MARGIN_S


def find_item_records(appender: IncrementalAppender, *, body_id: str, item_id: Any,
                      auth_event_ids: tuple = (), legacy_scan: bool = False,
                      legacy_action: Optional[str] = None,
                      legacy_since_ts: Optional[float] = None) -> dict:
    """Slice 35: read-only scan of the segmented audit chain for what is already
    recorded about one work item decided by `body_id`.

    Matches: AUTH_DECISION (actor == body_id and details.item_id == item_id, or its
    event_id is in auth_event_ids), WORK_DONE / POLL_OK (details.body_id == body_id and
    details.item_id == item_id). The first AUTH_DECISION per item is the decision of
    record. Reads segment files line by line; never writes, never locks, never creates.
    Cost is linear in the chain, so callers use it only for an orphaned item. Raises on
    IO errors: the caller must treat that as "unknown", never as "not decided".

    Slice 36: with legacy_scan=True, `found["legacy"]` is the first item-less
    AUTH_DECISION / WORK_DONE / POLL_OK that could plausibly be this item's own record
    (see _legacy_candidate), else None. Same single read-only pass.

    Slice 40: the scan covers the base events.json as well as the segments (base first,
    then segments, de-duplicated by event_id), so item_id lookups and the legacy scan
    see decisions written before segmentation. A missing base means "no base". A base
    that exists but cannot be read completely raises AuditBaseUnreadable, which callers
    treat as "unknown". Still read-only: no writes, no locks, nothing created.
    """
    wanted = {str(x) for x in auth_event_ids if x is not None}
    found: dict = {"auth": None, "auth_by_event_id": None, "work_done": None, "poll_ok": None,
                   "legacy": None}
    if legacy_scan:
        # slice 39: every legacy candidate (not only the first), plus the follow-up and
        # AUTH_DECISION events needed to attribute a candidate to some work by linkage.
        found.update(legacy_candidates=[], followups=[], auth_index={})
    sid = None if item_id is None else str(item_id)
    # slice 40: base events.json first, then segments, de-duplicated by event_id.
    for ev in _iter_audit_events_with_base(appender):
        et = ev.get("event_type")
        d = ev.get("details") if isinstance(ev.get("details"), dict) else {}
        if legacy_scan and et in (WORK_DONE_EVENT_TYPE, POLL_OK_EVENT_TYPE):
            found["followups"].append(ev)
        if legacy_scan and et == AUDIT_EVENT_TYPE:
            found["auth_index"][_audit_id(ev.get("event_id"))] = ev
        if (legacy_scan
                and et in (AUDIT_EVENT_TYPE, WORK_DONE_EVENT_TYPE, POLL_OK_EVENT_TYPE)
                and _legacy_candidate(ev, d, body_id=body_id, action=legacy_action,
                                      since_ts=legacy_since_ts)):
            found["legacy_candidates"].append(ev)
            if found["legacy"] is None:
                found["legacy"] = ev
        if et == AUDIT_EVENT_TYPE:
            if (str(ev.get("event_id")) in wanted and found["auth_by_event_id"] is None
                    and sid is not None and ev.get("actor") == body_id
                    and d.get("item_id") is not None and str(d.get("item_id")) == sid):
                # An event id alone is not evidence for this body/item: a work.done
                # link must resolve to the same actor and work, never another item's grant.
                found["auth_by_event_id"] = ev
            if (found["auth"] is None and sid is not None
                    and ev.get("actor") == body_id
                    and d.get("item_id") is not None and str(d.get("item_id")) == sid):
                found["auth"] = ev
        elif et in (WORK_DONE_EVENT_TYPE, POLL_OK_EVENT_TYPE) and sid is not None:
            if d.get("body_id") == body_id and d.get("item_id") is not None \
                    and str(d.get("item_id")) == sid:
                key = "work_done" if et == WORK_DONE_EVENT_TYPE else "poll_ok"
                if found[key] is None:
                    found[key] = ev
    return found


# ---------------------------------------------------------------- slice 40: base scan

class AuditBaseUnreadable(Exception):
    """Slice 40: the base events.json exists but cannot be read completely (permission,
    truncated, malformed, changed while reading). Callers must treat this as
    "unknown", never as "no base" / "not decided"."""


_BASE_WS = " \t\r\n"


def iter_base_events_strict(path: Path, chunk: int = 1 << 20) -> Iterator[dict]:
    """Slice 40: stream the events of the base events.json ({"events": [...], ...})
    object by object with bounded memory (chunk + largest single event), and raise
    ValueError if the file is truncated or not well-formed JSON of that shape.

    Unlike streaming_chain.iter_base_events (built for checkpointed verification, which
    stops quietly at a torn tail), this reader is strict: a missing closing ']', a
    truncated or invalid element, a trailing comma, a missing "events" array, or junk
    after the top-level object is an error. Top-level keys may come in any order.
    Opens the file read-only; never writes, locks, or creates anything.
    """
    dec = json.JSONDecoder()
    import codecs
    utf8 = codecs.getincrementaldecoder("utf-8")()
    with open(path, "rb") as fh:
        buf = ""
        pos = 0
        eof = False

        def more() -> bool:
            nonlocal buf, pos, eof
            if eof:
                return False
            b = fh.read(chunk)
            if pos:
                buf = buf[pos:]
                pos = 0
            if not b:
                eof = True
                buf += utf8.decode(b"", True)  # incomplete trailing char -> error
                return False
            buf += utf8.decode(b)  # UnicodeDecodeError -> malformed
            return True

        def skip_ws() -> None:
            nonlocal pos
            while True:
                n = len(buf)
                while pos < n and buf[pos] in _BASE_WS:
                    pos += 1
                if pos < n or not more():
                    return

        def decode_one():
            """Decode one complete JSON value at pos; ValueError if truncated/invalid."""
            nonlocal pos
            while True:
                try:
                    obj, end = dec.raw_decode(buf, pos)
                except json.JSONDecodeError:
                    if more():
                        continue
                    raise ValueError("base truncated or malformed")
                except RecursionError:
                    raise ValueError("base nesting too deep")
                if end == len(buf) and not eof:
                    more()  # a number / literal at the buffer end may continue
                    continue
                pos = end
                return obj

        skip_ws()
        if pos >= len(buf) or buf[pos] != "{":
            raise ValueError("base is not a JSON object")
        pos += 1
        seen_events = False
        first_key = True
        while True:
            skip_ws()
            if pos >= len(buf):
                raise ValueError("base truncated in top-level object")
            c = buf[pos]
            if c == "}":
                pos += 1
                break
            if not first_key:
                if c != ",":
                    raise ValueError("expected ',' in top-level object")
                pos += 1
                skip_ws()
                if pos >= len(buf):
                    raise ValueError("base truncated in top-level object")
                if buf[pos] == "}":
                    raise ValueError("trailing comma in top-level object")
            first_key = False
            if buf[pos] != '"':
                raise ValueError("expected key in top-level object")
            key = decode_one()
            skip_ws()
            if pos >= len(buf) or buf[pos] != ":":
                raise ValueError("expected ':' in top-level object")
            pos += 1
            skip_ws()
            if pos >= len(buf):
                raise ValueError("base truncated in top-level object")
            if key != "events":
                decode_one()  # other top-level value: parsed for validity, discarded
                continue
            if seen_events:
                raise ValueError("duplicate 'events' key in base")
            seen_events = True
            if buf[pos] != "[":
                raise ValueError("base 'events' is not an array")
            pos += 1
            first_ev = True
            while True:
                skip_ws()
                if pos >= len(buf):
                    raise ValueError("base truncated inside events array")
                if buf[pos] == "]":
                    pos += 1
                    break
                if not first_ev:
                    if buf[pos] != ",":
                        raise ValueError("expected ',' in events array")
                    pos += 1
                    skip_ws()
                    if pos >= len(buf):
                        raise ValueError("base truncated inside events array")
                    if buf[pos] == "]":
                        raise ValueError("trailing comma in events array")
                first_ev = False
                if buf[pos] != "{":
                    raise ValueError("non-object event in base")
                ev = decode_one()
                if not isinstance(ev, dict):
                    raise ValueError("non-object event in base")
                yield ev
        if not seen_events:
            raise ValueError("base has no 'events' array")
        skip_ws()
        if pos < len(buf) or not eof:
            # anything left (or still readable) after the closing brace
            rest = buf[pos:]
            while True:
                b = fh.read(chunk)
                if not b:
                    rest += utf8.decode(b"", True)
                    break
                rest += utf8.decode(b)
            if rest.strip(_BASE_WS):
                raise ValueError("junk after top-level object in base")


def _iter_audit_events_with_base(appender: "IncrementalAppender") -> Iterator[dict]:
    """Read the base+segment chain with read-only integrity and hash-link checks.

    Events are de-duplicated by event_id while streaming. Base checkpoints may overlap
    older segments, so hash links are validated by event_id neighbours after the scan,
    not by assuming that base-before-segment is chronological order. If event_id 1 is
    present it must start at GENESIS. self_hash_status accepts valid hashes and the
    established legacy termination shape. A missing base keeps the older 'no base'
    boundary; only links whose neighbour is present can be verified.

    Corrupt hashes, broken links, unreadable files and duplicate ids with different
    content raise AuditBaseUnreadable. No checkpoint is written and no chain is changed.
    """
    import stat as _stat
    base = Path(appender.base)
    try:
        lst = os.lstat(base)
    except FileNotFoundError:
        lst = None
    except OSError as exc:
        raise AuditBaseUnreadable(f"base stat failed: {type(exc).__name__}")
    # event_id -> (16-byte content digest, 32-byte prev hash, 32-byte declared hash).
    # One compact record per event replaces separate dedup/link maps; full event
    # objects are yielded and released instead of being retained.
    records: dict[int, tuple] = {}
    event_count = 0

    def _compact_hash(value) -> bytes:
        if isinstance(value, str) and len(value) == 64:
            try:
                return bytes.fromhex(value)
            except ValueError:
                pass
        return str(value).encode("utf-8")

    def verify_link(ev: dict) -> None:
        nonlocal event_count
        status = self_hash_status(ev)
        if status not in ("ok", "legacy_termination_exempt"):
            raise AuditBaseUnreadable(f"audit self-hash check failed: {status}")
        event_count += 1
        eid = _audit_id(ev.get("event_id"))
        if eid is not None:
            content = records[eid][0]
            records[eid] = (content, _compact_hash(ev.get("prev_hash")), _compact_hash(ev.get("hash")))

    def fresh(ev: dict) -> bool:
        eid = _audit_id(ev.get("event_id"))
        if eid is None:
            return True
        digest = hashlib.sha256(
            json.dumps(ev, sort_keys=True, default=str).encode("utf-8")).digest()[:16]
        previous = records.get(eid)
        if previous is None:
            records[eid] = (digest, None, None)
            return True
        if previous[0] == digest:
            return False
        raise AuditBaseUnreadable(f"audit event_id {eid} appears twice with different content")

    if lst is not None:
        if _stat.S_ISLNK(lst.st_mode) and not base.exists():
            raise AuditBaseUnreadable("base is a dangling symlink")
        try:
            st0 = os.stat(base)
            if not _stat.S_ISREG(st0.st_mode):
                raise AuditBaseUnreadable("base is not a regular file")
            for ev in iter_base_events_strict(base):
                if fresh(ev):
                    verify_link(ev)
                    yield ev
            st1 = os.stat(base)
        except AuditBaseUnreadable:
            raise
        except OSError as exc:
            raise AuditBaseUnreadable(f"base unreadable: {type(exc).__name__}")
        except (ValueError, UnicodeDecodeError) as exc:
            raise AuditBaseUnreadable(f"base truncated or malformed: {exc}")
        sig = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)  # noqa: E731
        if sig(st0) != sig(st1):
            raise AuditBaseUnreadable("base changed while being read")
    from streaming_chain import iter_segment_events
    for path in segment_paths(appender.seg_dir):
        for ev, _s, _e in iter_segment_events(path):
            if fresh(ev):
                verify_link(ev)
                yield ev
    for eid, (_content, prev_hash, _declared_hash) in records.items():
        previous = records.get(eid - 1)
        if previous is not None and prev_hash != previous[2]:
            raise AuditBaseUnreadable(f"audit prev_hash mismatch at event_id {eid}")
    ordered_ids = sorted(records)
    for previous_id, current_id in zip(ordered_ids, ordered_ids[1:]):
        if current_id != previous_id + 1:
            raise AuditBaseUnreadable(f"audit event_id gap: missing {previous_id + 1}")
    if lst is not None and 1 in records and records[1][1] != bytes.fromhex(GENESIS):
        raise AuditBaseUnreadable("audit event_id 1 does not start at genesis")
    # Optional chain-external anchor maintained by the existing appender. Missing
    # anchor keeps the older behavior and provides no tail-authenticity guarantee.
    anchor_path = getattr(appender, "ckpt", None)
    if anchor_path is None:
        return
    anchor_path = Path(anchor_path)
    try:
        with anchor_path.open("r", encoding="utf-8") as handle:
            anchor = json.load(handle)
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        raise AuditBaseUnreadable(f"recovery anchor unreadable: {type(exc).__name__}")
    if not isinstance(anchor, dict) or anchor.get("verified_ok") is not True:
        raise AuditBaseUnreadable("recovery anchor is not verified")
    expected_count = anchor.get("total_verified")
    if isinstance(expected_count, bool) or not isinstance(expected_count, int) or expected_count < 0:
        raise AuditBaseUnreadable("recovery anchor has invalid total_verified")
    if expected_count != event_count:
        raise AuditBaseUnreadable(f"recovery anchor count mismatch: {expected_count} != {event_count}")
    actual_tail = records[ordered_ids[-1]][2] if ordered_ids else bytes.fromhex(GENESIS)
    expected_tail = _compact_hash(anchor.get("prev_hash") or GENESIS)
    if actual_tail != expected_tail:
        raise AuditBaseUnreadable("recovery anchor tail hash mismatch")
