"""Body loop: local pull flow; upstream absence is a fluctuation, not a fence.

Unlike the live Laplace-style core (90s no poll -> fence / 503), this loop
keeps its local derived state flowing when the upstream is missing. Absence
is recorded as an irreversible event and the body continues.

Slice 33: the result flows back. After this loop decides on an item whose origin is
peer_work_intake (allowed and completion recorded -> done; denied -> denied), it appends
one irreversible work.result to this body's own stream, carrying work_id, outcome,
from_peer (the offering body) and the deny reason if any. Local ordinary upstream items
get no work.result. The result is not an authorization: a gear in it is a claim.

Slice 29: only the edges of an absence are recorded. upstream.absent is appended when
the upstream goes from having work to empty; continued idle ticks append nothing.
upstream.present is appended when work returns after a recorded absence, before the
work is processed. "Already absent" is read from this body's own stream (latest
upstream.absent / upstream.present), not from a discardable cursor. Authorization is
unchanged.

Slice 34: decide peer_work_intake at most once. The local spool is a discardable
queue; irreversible memory is this body's own stream. For origin == peer_work_intake
the loop peeks the head, appends work.pulled first, and only then drops the spool
line. If work.pulled cannot be appended, the item is neither decided nor dropped
(this tick is a fluctuation). If the stream already has work.pulled for that work
id, the spool line is dropped and the item is not decided again. Ordinary local
upstream items still use the combined take (remove then process). No central
ledger, no fence.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Protocol

from .derived_state import DerivedState
from .event_stream import EventStream, EventStreamIntegrityError
from .absence_edges import (
    AbsenceEdgeMemory,
    UPSTREAM_ABSENT_KIND,
    UPSTREAM_PRESENT_KIND,
)
from .gears import decide_authorization


class Upstream(Protocol):
    def pull(self) -> Optional[dict[str, Any]]:
        """Return one work item, or None if absent / empty.

        Combined take: see the head and remove it from the work queue.
        """

    def peek(self) -> Optional[tuple[dict[str, Any], bytes]]:
        """Slice 34: see the head without removing it. None if absent / empty."""

    def drop_first(self, token: bytes) -> bool:
        """Slice 34: remove the head if it is still the peeked line `token`."""


def _replace_bytes(path: Path, data: bytes) -> None:
    """Rewrite a discardable queue file atomically (temp file in same dir + rename)."""
    fd, tmp_name = tempfile.mkstemp(prefix=".spool-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


@dataclass
class FileUpstream:
    """File-based upstream for the prototype (no network to production).

    Reads JSON lines from a spool file. Missing file or empty spool => absent.
    The spool is a discardable work queue, never the append-only audit stream.

    Slice 34: peek() sees the head without removing it; drop_first() removes the head
    (only if it is the line the caller committed on). pull() keeps the old combined
    behaviour (peek then drop) for ordinary local items.
    """

    path: Path | str

    def _read_head(self) -> tuple[Optional[bytes], bytes]:
        """Return (first raw line or None if missing/blank, rest bytes). Creates nothing."""
        path = Path(self.path)
        if not path.exists():
            return None, b""
        with open(path, "rb") as fh:
            first = fh.readline()
            rest = fh.read()
        if not first.strip():
            return None, rest
        return first, rest

    @staticmethod
    def _parse(first: bytes) -> dict[str, Any]:
        try:
            return json.loads(first.decode("utf-8"))
        except json.JSONDecodeError:
            return {"kind": "malformed", "raw": first.decode("utf-8", errors="replace")}

    def peek(self) -> Optional[tuple[dict[str, Any], bytes]]:
        """Slice 34: see the head without removing it: (item, raw line token).
        None if the spool is missing or its head is empty."""
        first, _rest = self._read_head()
        if first is None:
            return None
        return self._parse(first), first

    def drop_first(self, token: bytes) -> bool:
        """Slice 34: remove the head line only if it is still the line `token` that was
        committed on. Rewrite by temp file + rename, so a crash mid-rewrite leaves the
        old spool intact (never a torn queue). The spool is a discardable queue only."""
        path = Path(self.path)
        first, rest = self._read_head()
        if first is None or first != token:
            return False
        _replace_bytes(path, rest)
        return True

    def pull(self) -> Optional[dict[str, Any]]:
        """Ordinary combined take (pre-slice-34 behaviour): take the head and remove it."""
        first, rest = self._read_head()
        if first is None:
            return None
        path = Path(self.path)
        # Rewrite spool without the first line (work queue, not audit).
        with open(path, "wb") as fh:
            fh.write(rest)
        return self._parse(first)


def _audit_int(value: Any) -> Optional[int]:
    """Slice 39: an audit event id (int) or None. Own-stream event ids are UUID strings,
    so a UUID never passes as an audit id."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


# Process-local serialization for all BodyLoop objects using the same stream root.
# This covers fresh LocalBody objects in one process. It is deliberately not described
# as a cross-process lock: separate processes must retain the one-writer-per-chain rule.
_TICK_LOCKS: dict[str, threading.RLock] = {}
_TICK_LOCKS_GUARD = threading.Lock()


def _tick_lock_for(root: Path | str) -> threading.RLock:
    key = os.path.normcase(str(Path(root).resolve()))
    with _TICK_LOCKS_GUARD:
        return _TICK_LOCKS.setdefault(key, threading.RLock())


class BodyLoop:
    """One tick: catch up state, pull upstream, authorize, append outcomes."""

    def __init__(
        self,
        stream: EventStream,
        state: DerivedState,
        upstream: Upstream,
        *,
        body_id: str = "body-local-01",
        audit_decider: Any = None,
        audit_results: bool = False,
        side_current: Any = None,
        local_body_stream: bool = False,
    ) -> None:
        """audit_decider (slice 9): an AuditedGearDecider. When given, every auth
        decision is written once to the A-format segmented audit chain through the
        incremental append path, and server_gear is derived from that chain's verified
        checkpoint. When None (slice 25), there is no cross-checked server gear: the
        gear is unknown and every authorization denies (auth.decision in event_stream).
        The prototype event stream and the DerivedState gear cache are never an authority.

        local_body_stream (slice 24): True for a LocalBody, whose event stream is the
        body's *own* local stream. That stream is never an authority for the server
        gear: a gear.set in it is only a recorded claim. Authorization then uses only
        the audit-chain cross-checked server gear (AuditedGearDecider.decide_from_chain);
        with no audit_decider the gear is unknown and the decision is a deny. It never
        falls back to the DerivedState gear (default 1) and never defaults to LET_GO (4).
        Slice 25: superseded -- without an audit_decider every BodyLoop (single loop or
        local body) treats the gear as unknown and denies, so this flag no longer
        changes behaviour. Kept for call compatibility."""
        self.stream = stream
        self._tick_lock = _tick_lock_for(stream.root)
        self.state = state
        self.upstream = upstream
        self.body_id = body_id
        self.audit_decider = audit_decider
        self._unconfirmable: set[str] = set()  # slice 36: orphans with a legacy item-less audit record after the pull (in-memory, discardable)
        # slice 13: also record WORK_DONE / POLL_OK in the segmented audit chain
        self.audit_results = bool(audit_results) and audit_decider is not None
        self.fenced = False  # intentionally unused for absence; kept False.
        # slice 22: optional SideCurrent (旁流). After each tick has finished its own
        # decision and recording, one side-current step checks exactly one sealed file.
        # This tick's decision only used divergence already known before it; the step
        # runs afterwards and can never fence the body.
        self.side_current = side_current
        self.local_body_stream = bool(local_body_stream)

    def tick(self) -> dict[str, Any]:
        # Check/commit, decision and recovery are one process-local critical section.
        # Otherwise a second tick can enter recovery after work.pulled commits but
        # before the first tick's decision becomes visible.
        with self._tick_lock:
            try:
                if self.side_current is None:
                    return self._tick()
                out = self._tick()
            except EventStreamIntegrityError as exc:
                # A corrupt own stream is unconfirmable, not absence. Do not decide or
                # write a result this tick; a later tick can retry after repair.
                out = self._idle_continue(
                    0, reason="own_stream_unreadable",
                    extra={"stream_error": exc.kind},
                )
            except Exception:
                # the tick itself failed; still let the side-current flow one step
                if self.side_current is not None:
                    self._side_step()
                raise
            if self.side_current is not None:
                out["side_current"] = self._side_step()
            return out

    def _side_step(self) -> dict[str, Any]:
        """One side-current step (one sealed file). Never raises, never fences."""
        try:
            r = self.side_current.step()
            d = r.as_dict() if hasattr(r, "as_dict") else dict(r)
            d["stepped"] = True
            return d
        except Exception as exc:
            return {"stepped": False, "error": f"{type(exc).__name__}: {exc}"}

    def _tick(self) -> dict[str, Any]:
        item, out = self._tick_inner()
        self._record_peer_work_result(item, out)
        # slice 35: at most one pulled-but-resultless item gets an outcome per tick.
        exclude: set[str] = set()
        if isinstance(item, dict) and item.get("origin") == "peer_work_intake":
            wid = self._norm_work_id(item.get("work_id", item.get("id")))
            if wid is not None:
                exclude.add(wid)
        rec = self._recover_one(exclude)
        if rec is not None:
            out["recovery"] = rec
        return out

    def _norm_work_id(self, value: Any) -> Optional[str]:
        if value is None or isinstance(value, (bool, dict, list, tuple, set)):
            return None
        text = str(value).strip()
        return text or None

    def _peer_intake_already_pulled(self, work_id: Any) -> bool:
        """True if this body's own stream already has work.pulled for this peer intake."""
        wid = self._norm_work_id(work_id)
        if wid is None:
            return False
        for event, _seg, _off in self.stream.iter_events():
            if event.kind != "work.pulled":
                continue
            payload = event.payload if isinstance(event.payload, dict) else {}
            if payload.get("origin") != "peer_work_intake":
                continue
            if self._norm_work_id(payload.get("work_id")) == wid:
                return True
        return False

    def _append_work_pulled(self, item: dict[str, Any]) -> bool:
        """Append irreversible work.pulled. False on failure (do not decide / drop)."""
        try:
            self.stream.append(
                "work.pulled",
                {
                    "body_id": self.body_id,
                    "work_id": item.get("work_id"),
                    "origin": "peer_work_intake",
                    # slice 35: the item as pulled, so a never-decided pulled item can
                    # be decided later from own-stream memory alone (spool is a cache).
                    "item": {k: item[k] for k in item if k != "secret"},
                },
            )
            return True
        except Exception:
            return False

    def _maybe_record_upstream_present(self) -> None:
        """Slice 29: recovery edge before processing. Never fences."""
        edges = AbsenceEdgeMemory(self.stream)
        if edges.note_upstream_present():
            try:
                self.stream.append(
                    UPSTREAM_PRESENT_KIND,
                    {"body_id": self.body_id, "ts_local": time.time(), "edge": "end"},
                )
            except Exception:
                pass

    def _observe_gear_fields(self) -> dict[str, Any]:
        if self.audit_decider is None:
            return {
                "server_gear": None,
                "server_gear_display": "unknown",
                "server_gear_origin": "no_audit_cross_check",
            }
        ac = str(Path(__file__).resolve().parent.parent / "audit_chain")
        if ac not in sys.path:
            sys.path.insert(0, ac)
        from audited_decision import observe_cross_checked_gear
        g, origin = observe_cross_checked_gear(self.audit_decider.appender)
        return {
            "server_gear": g,
            "server_gear_display": g if g is not None else "unknown",
            "server_gear_origin": origin,
        }

    def _idle_continue(
        self,
        applied: int,
        *,
        reason: str,
        event_id: Any = None,
        absence_edge_recorded: bool = False,
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        out = {
            "status": "continue",
            "reason": reason,
            "fenced": False,
            "applied": applied,
            "event_id": event_id,
            "absence_edge_recorded": absence_edge_recorded,
            **self._observe_gear_fields(),
        }
        if extra:
            out.update(extra)
        return out

    def _take_from_upstream(self) -> tuple[Optional[dict[str, Any]], str]:
        """Slice 34: take one upstream item ready to decide.

        Returns (item, status):
          - ("absent"): nothing to take
          - ("ready"): item is committed (peer: work.pulled recorded and spool dropped;
            ordinary local: spool dropped as before) and may be decided
          - ("not_committed"): peeked a peer_work_intake head but work.pulled could not
            be appended; spool left unchanged; do not decide this tick (fluctuation)

        For peer_work_intake: peek -> (if already pulled: drop, try next) -> append
        work.pulled -> drop with the peeked token. Never drop before a successful
        work.pulled. Never decide when work.pulled failed. No fence.
        """
        while True:
            head = self.upstream.peek()
            if head is None:
                return None, "absent"
            item, token = head

            if not isinstance(item, dict) or item.get("origin") != "peer_work_intake":
                # ordinary local upstream: combined take as before (remove, then process),
                # including the pre-slice-34 in-place spool rewrite.
                item = self.upstream.pull()
                if item is not None:
                    self._maybe_record_upstream_present()
                return item, ("ready" if item is not None else "absent")

            if self._peer_intake_already_pulled(item.get("work_id")):
                # work.pulled already in own stream: drop the stale queue line and do not
                # decide it again. The line was already committed once, so dropping it is
                # not new upstream work: no upstream.present edge is recorded for it. If
                # the queue did not change (drop failed or refused), stop here as a
                # fluctuation instead of spinning on the same head.
                if not self._drop_quietly(token):
                    return None, "not_committed"
                continue

            # Slice 29: upstream has work after a recorded absence -> recovery edge,
            # recorded before work.pulled.
            self._maybe_record_upstream_present()
            if not self._append_work_pulled(item):
                return None, "not_committed"
            # work.pulled is the irreversible commit. Drop is best-effort on the
            # discardable queue: if it fails, still decide once; a later tick that
            # peeks the same head will see work.pulled and drop without deciding.
            self._drop_quietly(token)
            return item, "ready"

    def _drop_quietly(self, token: Any) -> bool:
        """Drop a committed head from the discardable queue. Never raises."""
        try:
            return bool(self.upstream.drop_first(token))
        except Exception:
            return False

    def _tick_inner(self) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
        """One decision attempt. Returns (item or None, tick result)."""
        applied = self.state.catch_up(self.stream)
        item, take = self._take_from_upstream()

        if take == "not_committed":
            # Slice 34: peeked peer work but could not make irreversible memory.
            # Leave the spool line; do not decide; not an absence edge.
            self.state.catch_up(self.stream)
            return None, self._idle_continue(
                applied,
                reason="upstream_pull_not_committed",
                extra={"pull_committed": False},
            )

        if item is None:
            # Fluctuation, not a fence. Slice 29: record only the edge (absence begins).
            # A continuing absence is not a new happening every tick. The memory of
            # "already absent" is this body's own stream (latest upstream.absent /
            # upstream.present), not a discardable cursor.
            edges = AbsenceEdgeMemory(self.stream)
            ev = None
            if edges.note_upstream_absent():
                ev = self.stream.append(
                    UPSTREAM_ABSENT_KIND,
                    {"body_id": self.body_id, "ts_local": time.time(), "edge": "begin"},
                )
            self.state.catch_up(self.stream)
            return item, self._idle_continue(
                applied,
                reason="upstream_absent",
                event_id=ev.event_id if ev is not None else None,
                absence_edge_recorded=ev is not None,
            )

        return item, self._decide(item, applied)

    def _decide(self, item: dict[str, Any], applied: int) -> dict[str, Any]:
        """Decide one item (slice 35: factored out of _tick_inner so a recovered,
        never-decided peer item goes through exactly the same path). Returns the tick
        result dict. Unknown server gear denies; never defaults to LET_GO."""
        action = str(item.get("action") or "observe")
        claimed = item.get("claimed_gear")  # recorded, never authorizes

        if self.audit_decider is not None:
            # Slice 9: one AUTH_DECISION in the segmented audit chain. Any audit failure
            # (unverifiable tail, bad checkpoint, race, IO) makes this decision a deny;
            # the loop itself keeps running and is not fenced.
            extra: dict[str, Any] = {}
            if item.get("origin") == "peer_work_intake":
                # slice 35: tie the audit decision to the work item so "decided" can be
                # told from "never decided" after a crash (new events only).
                extra["item_id"] = self._norm_work_id(item.get("work_id"))
            else:
                # slice 36: say "this is not a peer work item", so it cannot be mistaken
                # for a legacy, unattributed decision (new events only).
                extra["item_scope"] = "local"
            audited = self.audit_decider.decide_from_chain(
                action=action, claimed_gear=claimed, body_id=self.body_id, **extra,
            )
            decision_dict = audited.as_dict()
            if not audited.allowed:
                return {
                    "status": "denied",
                    "reason": audited.reason,
                    "fenced": False,
                    "applied": applied,
                    "event_id": audited.audit_event_id,
                    "audit_recorded": audited.audit_recorded,
                    "decision": decision_dict,
                    "server_gear": audited.server_gear,
                }
            if self.audit_results:
                return self._audited_results(item, action, audited, decision_dict, applied)

            work_ev = self.stream.append(
                "work.done",
                {
                    "body_id": self.body_id,
                    "action": action,
                    "item_id": item.get("id"),
                    "work_id": item.get("work_id", item.get("id")),  # slice 35
                    "server_gear": audited.server_gear,
                    "audit_event_id": audited.audit_event_id,
                },
            )
            self.stream.append("poll.ok", {"body_id": self.body_id})
            self.state.catch_up(self.stream)
            return {
                "status": "ok",
                "reason": "work_done",
                "fenced": False,
                "applied": applied,
                "event_id": work_ev.event_id,
                "audit_event_id": audited.audit_event_id,
                "audit_recorded": True,
                "decision": decision_dict,
                "server_gear": audited.server_gear,
            }

        # Slice 25: no audit cross-check -> server gear unknown -> deny (single loop and
        # local body alike). The slice-1 path that authorized from the DerivedState gear
        # (which any stream writer could raise with gear.set) is removed.
        return self._deny_without_cross_check(item, action, claimed, applied)

    # --- slice 33: the result flows back ---------------------------------

    def _record_peer_work_result(
        self, item: Optional[dict[str, Any]], out: dict[str, Any]
    ) -> None:
        """After a decision on a peer-intaken item, append one work.result to this
        body's own stream (irreversible). Only for origin == peer_work_intake; local
        ordinary upstream items get none. outcome: "done" (allowed and completion
        recorded) or "denied". result_unrecorded (allowed but completion not recorded)
        is not a completed result and gets none here; slice 35 recovery gives it an
        honest "unrecorded" outcome on a later tick.

        work.result is not an authorization. Any gear it carries is copied as a claim
        (gear_is_claim). Never fences, never raises: a failed append is reported in the
        tick result as work_result_error and does not change the decision.
        """
        if not isinstance(item, dict) or item.get("origin") != "peer_work_intake":
            return
        status = out.get("status")
        if status == "ok":
            outcome = "done"
        elif status == "denied":
            outcome = "denied"
        else:
            return
        self._append_work_result(
            item, outcome,
            decision_event_id=out.get("event_id"),
            deny_reason=out.get("reason") if outcome == "denied" else None,
            server_gear=out.get("server_gear"),
            sink=out,
        )

    def _append_work_result(
        self,
        item: dict[str, Any],
        outcome: str,
        *,
        decision_event_id: Any,
        deny_reason: Any = None,
        server_gear: Any = None,
        recovered: Optional[str] = None,
        sink: Optional[dict[str, Any]] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> Optional[str]:
        """Append one work.result. Returns the event id, or None if the append failed
        (never raises). `recovered` ("result_only" | "redecided" | "unconfirmable")
        marks slice 35/37 results. `extra` adds slice 37 fields (never overriding the
        fixed ones above)."""
        wid = item.get("work_id", item.get("id"))
        payload: dict[str, Any] = {
            "work_id": wid,
            "outcome": outcome,
            "from_peer": item.get("from_peer"),  # the offering body (sender)
            "body_id": self.body_id,  # the deciding body (receiver)
            "offer_event_id": item.get("offer_event_id"),
            "action": (None if "action" in item and item.get("action") is None
                       else str(item.get("action") or "observe")),
            "decision_event_id": decision_event_id,
            "result_is_authorization": False,
            "fenced": False,
        }
        if item.get("offer_from_body") is not None:
            payload["offer_from_body"] = item.get("offer_from_body")
        if outcome == "denied":
            payload["deny_reason"] = deny_reason
        if outcome == "unrecorded":
            # authorized, but no completion was ever recorded: explicitly not done
            payload["authorized"] = True
            payload["completion_recorded"] = False
        if server_gear is not None:
            # a gear in a result is only a claim (and is absent when unknown)
            payload["server_gear_claim"] = server_gear
            payload["gear_is_claim"] = True
        if recovered:
            payload["recovered"] = True
            payload["recovery"] = recovered
        for k, v in (extra or {}).items():
            payload.setdefault(k, v)
        try:
            ev = self.stream.append("work.result", payload)
        except Exception as exc:
            if sink is not None:
                sink["work_result_recorded"] = False
                sink["work_result_error"] = f"{type(exc).__name__}: {exc}"
            return None
        if sink is not None:
            sink["work_result_recorded"] = True
            sink["work_result_event_id"] = ev.event_id
            sink["work_result_outcome"] = outcome
        return ev.event_id

    # --- slice 35: a pulled item gets an outcome ---------------------------

    def _recovery_candidates(self) -> list[str]:
        """Work ids (oldest pulled first) that this body's own stream shows as
        work.pulled (origin peer_work_intake) but without any work.result. One
        streaming pass over the own stream; nothing is created or written."""
        pulled: dict[str, None] = {}
        resulted: set[str] = set()
        for event, _seg, _off in self.stream.iter_events():
            payload = event.payload if isinstance(event.payload, dict) else {}
            if event.kind == "work.pulled":
                if payload.get("origin") == "peer_work_intake":
                    wid = self._norm_work_id(payload.get("work_id"))
                    if wid is not None:
                        pulled.setdefault(wid, None)
            elif event.kind == "work.result":
                wid = self._norm_work_id(payload.get("work_id"))
                if wid is not None:
                    resulted.add(wid)
        return [w for w in pulled if w not in resulted]

    def _recovery_facts(self, wid: str) -> dict[str, Any]:
        """Second pass, only for one orphaned work id: what its own stream recorded."""
        facts: dict[str, Any] = {"pulled": None, "intake": None, "deny": None, "done": None,
                                 "pulled_ts": None, "noted": False,
                                 # slice 39: own-stream records that name an audit event and a
                                 # work: [(audit event id, kind, named work ids)]
                                 "links": []}
        for event, _seg, _off in self.stream.iter_events():
            payload = event.payload if isinstance(event.payload, dict) else {}
            k = event.kind
            if k == "work.pulled":
                if (payload.get("origin") == "peer_work_intake"
                        and self._norm_work_id(payload.get("work_id")) == wid
                        and facts["pulled"] is None):
                    facts["pulled"] = payload
                    facts["pulled_ts"] = getattr(event, "ts", None)
            elif k == "work.recovery.skipped":
                if self._norm_work_id(payload.get("work_id")) == wid:
                    facts["noted"] = True
            elif k == "work.intake":
                if self._norm_work_id(payload.get("work_id")) == wid and facts["intake"] is None:
                    facts["intake"] = payload
            elif k == "auth.decision":
                it = payload.get("item") if isinstance(payload.get("item"), dict) else {}
                ids = {self._norm_work_id(it.get("work_id")), self._norm_work_id(it.get("id"))}
                # only a recorded *denial* is recognised from the own stream: nothing
                # in it can stand for a grant (a body cannot write authority).
                if wid in ids and payload.get("allowed") is False and facts["deny"] is None:
                    facts["deny"] = (event.event_id, payload)
            elif k == "work.done":
                if payload.get("body_id") != self.body_id:
                    continue  # another body's completion is not this body's evidence
                ids = {self._norm_work_id(payload.get("work_id")),
                       self._norm_work_id(payload.get("item_id"))}
                if wid in ids and facts["done"] is None:
                    facts["done"] = (event.event_id, payload)
                # slice 39: written only after the grant whose audit id it carries.
                aid = _audit_int(payload.get("audit_event_id"))
                names = {x for x in ids if x is not None}
                if aid is not None and names:
                    facts["links"].append((aid, "work.done", names))
            elif k == "work.result":
                # slice 39: a peer result names the work and, when the decision was an
                # audit event, that audit event's id (denial: AUTH_DECISION; audit_results
                # completion: WORK_DONE; recovered unrecorded: AUTH_DECISION).
                if payload.get("body_id") != self.body_id:
                    continue
                if payload.get("recovered") and payload.get("outcome") in (
                        "unconfirmable", "item_unknown"):
                    continue  # these say nothing about a decision
                aid = _audit_int(payload.get("decision_event_id"))
                rw = self._norm_work_id(payload.get("work_id"))
                if aid is not None and rw is not None:
                    facts["links"].append((aid, "work.result", {rw}))
        return facts

    def _recovered_item(self, wid: str, facts: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Rebuild the item from own-stream memory: work.pulled's item (slice 35), else
        the work.intake record. None if neither says what the work was (then it is not
        decided from a guess)."""
        pulled = facts.get("pulled") or {}
        it = pulled.get("item")
        if isinstance(it, dict) and it.get("origin") == "peer_work_intake":
            out = dict(it)
            out.setdefault("work_id", wid)
            out.setdefault("id", wid)
            return out
        ip = facts.get("intake")
        if isinstance(ip, dict):
            item = {
                "id": wid, "work_id": wid,
                "action": str(ip.get("action") or "observe"),
                "origin": "peer_work_intake",
                "from_peer": ip.get("from_peer"),
                "offer_event_id": ip.get("offer_event_id"),
            }
            if ip.get("offer_from_body") is not None:
                item["offer_from_body"] = ip.get("offer_from_body")
            if "offer_claimed_gear" in ip:
                item["claimed_gear"] = ip.get("offer_claimed_gear")
            return item
        return None

    def _recorded_decision(self, wid: str, facts: dict[str, Any],
                           item: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """What irreversible record already says about this item's decision.

        Returns {"state": ...} with state one of
          "denied"      a denial is on record (own auth.decision, or audit AUTH_DECISION
                        whose details.item_id matches and which did not allow)
          "done"        allowed and completion recorded (own work.done confirmed by the
                        audit grant; or audit WORK_DONE and POLL_OK)
          "unrecorded"  an audit grant is on record but no completion is
          "undecided"   nothing on record: decide now
          "unknown"     records could not be read or confirmed: do nothing this tick
        Only own-stream records and (when an audit decider is bound) a read-only scan of
        the audit segments are consulted. Any doubt is "unknown", never "undecided":
        a second decision is worse than a late outcome.
        """
        deny = facts.get("deny")
        if deny is not None:
            ev_id, payload = deny
            return {"state": "denied", "decision_event_id": ev_id,
                    "deny_reason": payload.get("reason"), "server_gear": None}
        done = facts.get("done")
        done_audit_id = None
        if done is not None:
            done_audit_id = done[1].get("audit_event_id")
        if self.audit_decider is None:
            if done is not None:
                # a work.done in the own stream, with no audit chain to confirm the
                # grant: a body-writable claim, not evidence. Do nothing.
                return {"state": "unknown", "why": "work_done_unverifiable_without_audit"}
            return {"state": "undecided"}
        try:
            ac = str(Path(__file__).resolve().parent.parent / "audit_chain")
            if ac not in sys.path:
                sys.path.insert(0, ac)
            from audited_decision import find_item_records
            rec = find_item_records(
                self.audit_decider.appender, body_id=self.body_id, item_id=wid,
                auth_event_ids=(done_audit_id,) if done_audit_id else (),
                legacy_scan=True,
                legacy_action=(str((item or {}).get("action") or "observe") if item else None),
                legacy_since_ts=facts.get("pulled_ts"),
            )
        except Exception as exc:
            return {"state": "unknown", "why": f"audit_lookup_failed:{type(exc).__name__}"}
        direct_auth = rec.get("auth")
        linked_auth = rec.get("auth_by_event_id")
        if (direct_auth is not None and linked_auth is not None
                and str(direct_auth.get("event_id")) != str(linked_auth.get("event_id"))):
            return {"state": "unknown", "why": "conflicting_audit_decisions"}
        auth = direct_auth or linked_auth
        if auth is None:
            cands = rec.get("legacy_candidates")
            if cands is None:
                cands = [rec["legacy"]] if rec.get("legacy") is not None else []
            if cands:
                # slice 39: drop candidates that linkage proves belong to another work,
                # and recognise candidates that linkage proves are this item's own.
                verdict = self._legacy_by_linkage(wid, facts, rec, cands)
                if verdict is not None:
                    return verdict
            if done is not None:
                return {"state": "unknown", "why": "work_done_grant_not_found_in_audit"}
            return {"state": "undecided"}
        if done is not None:
            # own work.done completes only the AUTH_DECISION it names, and that event
            # must also belong to this body/work (checked by find_item_records).
            if (linked_auth is None
                    or str(linked_auth.get("event_id")) != str(done_audit_id)):
                return {"state": "unknown", "why": "work_done_grant_not_found_or_mismatched"}
        d = auth.get("details") if isinstance(auth.get("details"), dict) else {}
        if d.get("policy_allowed") is not True:
            return {"state": "denied", "decision_event_id": auth.get("event_id"),
                    "deny_reason": d.get("policy_reason"), "server_gear": d.get("server_gear")}

        def linked_completion(work_done, poll_ok) -> bool:
            if not work_done or not poll_ok:
                return False
            auth_id = auth.get("event_id")
            for followup in (work_done, poll_ok):
                fd = followup.get("details") if isinstance(followup.get("details"), dict) else {}
                if str(fd.get("auth_event_id")) != str(auth_id):
                    return False
                if fd.get("auth_hash") is not None and fd.get("auth_hash") != auth.get("hash"):
                    return False
                fid = _audit_int(followup.get("event_id"))
                if fid is None or fid <= (_audit_int(auth_id) or 0):
                    return False
            pd = poll_ok.get("details") if isinstance(poll_ok.get("details"), dict) else {}
            return (pd.get("work_event_id") is None
                    or str(pd.get("work_event_id")) == str(work_done.get("event_id")))

        completed = done is not None  # the own-done link was fully verified above
        if done is None:
            completed = linked_completion(rec.get("work_done"), rec.get("poll_ok"))
        return {"state": "done" if completed else "unrecorded",
                "decision_event_id": auth.get("event_id"), "server_gear": d.get("server_gear")}

    def _legacy_by_linkage(self, wid: str, facts: dict[str, Any], rec: dict[str, Any],
                           cands: list) -> Optional[dict[str, Any]]:
        """Slice 39: narrow the slice 36 legacy rule using only provable linkage.

        For every legacy candidate L the audit event D that holds its decision is L
        itself (AUTH_DECISION) or the AUTH_DECISION that L (WORK_DONE / POLL_OK) names in
        details.auth_event_id. D is attributed to the works named by records that were
        written *because of* D and that name their work:
          - own-stream work.done with audit_event_id == D (written only after that grant);
          - own-stream work.result of a peer work whose decision_event_id is D or a
            follow-up of D (written only after that item's decision);
          - audit WORK_DONE / POLL_OK naming D in auth_event_id and carrying an item_id.
        A follow-up link counts only if its auth_hash, when present, equals D's hash, and
        it comes after D in the chain.
        - D attributed only to works other than wid: L cannot be this item's record.
        - D attributed to wid (and nothing else): L is this item's own record -> decided.
        - otherwise (no attribution, or conflicting attributions): L still blocks.
        Returns None when no candidate blocks and none is this item's (=> undecided),
        the decided state when a candidate is this item's, else the unconfirmable state.
        """
        auth_index = rec.get("auth_index") or {}
        followups = rec.get("followups") or []
        fu_auth: dict[int, int] = {}
        fu_by_auth: dict[int, list] = {}
        for f in followups:
            fd = f.get("details") if isinstance(f.get("details"), dict) else {}
            fid, aid = _audit_int(f.get("event_id")), _audit_int(fd.get("auth_event_id"))
            if fid is None or aid is None or fid <= aid:
                continue
            a = auth_index.get(aid)
            if a is None:
                continue
            if fd.get("auth_hash") is not None and fd.get("auth_hash") != a.get("hash"):
                continue
            fu_auth[fid] = aid
            fu_by_auth.setdefault(aid, []).append(f)

        attrib: dict[int, set] = {}

        def add(eid: Optional[int], names: set) -> None:
            if eid is None:
                return
            d = eid if eid in auth_index else fu_auth.get(eid)
            if d is None:
                return
            attrib.setdefault(d, set()).update(names)

        for eid, _kind, names in facts.get("links") or []:
            add(eid, set(names))
        for f in followups:
            fd = f.get("details") if isinstance(f.get("details"), dict) else {}
            fid = _audit_int(f.get("event_id"))
            name = self._norm_work_id(fd.get("item_id"))
            if fid is not None and fid in fu_auth and name is not None:
                attrib.setdefault(fu_auth[fid], set()).add(name)

        blocking = None
        own: list = []
        for leg in cands:
            lid = _audit_int(leg.get("event_id"))
            if leg.get("event_type") == "AUTH_DECISION":
                d = lid
            else:
                d = fu_auth.get(lid)
            names = attrib.get(d, set()) if d is not None else set()
            if not names:
                if blocking is None:
                    blocking = leg
            elif names == {wid}:
                own.append((leg, d))
            elif wid in names:
                if blocking is None:
                    blocking = leg  # conflicting attributions: cannot tell
            # else: attributed only to other works -> not this item's record
        if blocking is not None:
            # slice 36/37: any still-unattributed candidate dominates a recognised own
            # outcome. Otherwise a second ambiguous record could be hidden by "own".
            return {"state": "unknown", "why": "legacy_itemless_audit_record_after_pull",
                    "unconfirmable": True,
                    "legacy_event_id": blocking.get("event_id"),
                    "legacy_event_type": blocking.get("event_type")}
        if own:
            return self._legacy_own_outcome(wid, facts, own, auth_index, fu_by_auth)
        return None

    def _legacy_own_outcome(self, wid: str, facts: dict[str, Any], own: list,
                            auth_index: dict, fu_by_auth: dict) -> dict[str, Any]:
        """Slice 39: a legacy record that linkage proves is this item's own decision.
        Report its real outcome; never decide again. Conflicting evidence -> unconfirmable."""
        decisions = {d for _leg, d in own}
        leg0 = own[0][0]
        unsure = {"state": "unknown", "why": "legacy_itemless_audit_record_after_pull",
                  "unconfirmable": True, "legacy_event_id": leg0.get("event_id"),
                  "legacy_event_type": leg0.get("event_type")}
        if len(decisions) != 1 or None in decisions:
            return unsure
        d = decisions.pop()
        auth = auth_index.get(d)
        if auth is None:
            return unsure
        ad = auth.get("details") if isinstance(auth.get("details"), dict) else {}
        if ad.get("policy_allowed") is not True:
            return {"state": "denied", "decision_event_id": auth.get("event_id"),
                    "deny_reason": ad.get("policy_reason"), "server_gear": ad.get("server_gear")}
        done = facts.get("done")
        completed = (done is not None
                     and str(done[1].get("audit_event_id")) == str(d))
        work_done = None
        poll_ok = None
        for followup in fu_by_auth.get(d, []):
            fd = followup.get("details") if isinstance(followup.get("details"), dict) else {}
            if (fd.get("body_id") != self.body_id
                    or self._norm_work_id(fd.get("item_id")) != wid):
                continue
            if followup.get("event_type") == "WORK_DONE":
                work_done = followup
            elif followup.get("event_type") == "POLL_OK":
                poll_ok = followup
        if work_done and poll_ok:
            pd = poll_ok.get("details") if isinstance(poll_ok.get("details"), dict) else {}
            completed = (pd.get("work_event_id") is None
                         or str(pd.get("work_event_id")) == str(work_done.get("event_id")))
        return {"state": "done" if completed else "unrecorded",
                "decision_event_id": auth.get("event_id"), "server_gear": ad.get("server_gear")}

    def _pulled_sender(self, facts: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Slice 38: who offered this work, read only from the own-stream work.pulled
        record (top level, or its item copy if one is present). Returns the routing
        fields, or None if no sender is named there. Nothing is guessed."""
        pulled = facts.get("pulled")
        if not isinstance(pulled, dict):
            return None
        sources = [pulled]
        if isinstance(pulled.get("item"), dict):
            sources.append(pulled["item"])
        out: dict[str, Any] = {}
        for key in ("from_peer", "offer_from_body", "from_body", "offer_event_id"):
            for src in sources:
                v = src.get(key)
                if isinstance(v, bool) or not isinstance(v, (str, int)):
                    continue
                if str(v).strip():
                    out[key] = str(v).strip()
                    break
        sender = out.get("from_peer") or out.get("offer_from_body") or out.get("from_body")
        if sender is None:
            return None
        res: dict[str, Any] = {"from_peer": out.get("from_peer") or sender,
                               "offer_event_id": out.get("offer_event_id")}
        if out.get("offer_from_body") is not None:
            res["offer_from_body"] = out["offer_from_body"]
        return res

    def _note_skip_once(self, wid: str, facts: dict[str, Any], info: dict[str, Any],
                        reason: str) -> None:
        """Slice 38: one own-stream work.recovery.skipped per orphan (checked in the
        stream, so a fresh object does not repeat it). Never raises, never fences."""
        if facts.get("noted"):
            return
        try:
            self.stream.append("work.recovery.skipped", {
                "body_id": self.body_id, "work_id": wid, "reason": reason,
                "decided": False, "result_is_authorization": False,
            })
            info["note_recorded"] = True
        except Exception:
            info["note_recorded"] = False

    def _recover_item_unknown(self, wid: str, facts: dict[str, Any]) -> dict[str, Any]:
        """Slice 38: an orphan whose item cannot be rebuilt (no work.pulled.item, no
        work.intake). The item content is never guessed and the item is never decided.

        1. Decision status from records that do not need the content: own-stream
           auth.decision denial by work_id, own work.done, audit records by item_id.
        2. Already decided -> the real outcome (denied / done / unrecorded), if the
           sender is named in work.pulled.
        3. Otherwise (nothing on record, or a legacy item-less audit record, or a
           work.done that cannot be confirmed) -> explicit outcome "item_unknown".
        4. Sender not named in work.pulled -> nothing to flow back to: skip, with one
           own-stream note at most.
        Transient audit read errors stay a skip and are retried next tick.
        """
        rec = self._recorded_decision(wid, facts, None)
        state = rec["state"]
        sender = self._pulled_sender(facts)
        info: dict[str, Any] = {"work_id": wid, "item_unknown": True}
        if state == "unknown" and not rec.get("unconfirmable"):
            if str(rec.get("why", "")).startswith("audit_lookup_failed"):
                # transient read error: retry next tick, write nothing
                info.update(status="skipped", reason=rec.get("why"))
                return info
            # a work.done that the audit cannot confirm is not evidence of completion;
            # the decision status cannot be established -> explicit unknown outcome.
        if sender is None:
            info.update(status="skipped", reason="item_unknown", sender_known=False)
            self._note_skip_once(wid, facts, info, "item_unknown_sender_unknown")
            self.state.catch_up(self.stream)
            return info
        item: dict[str, Any] = {
            "id": wid, "work_id": wid, "origin": "peer_work_intake",
            "from_peer": sender["from_peer"],
            "offer_event_id": sender.get("offer_event_id"),
            "action": None,  # not known: never guessed (see below)
        }
        if sender.get("offer_from_body") is not None:
            item["offer_from_body"] = sender["offer_from_body"]
        if state in ("denied", "done", "unrecorded"):
            info.update(mode="result_only", outcome=state, item_content_known=False)
            self._append_work_result(
                item, state,
                decision_event_id=rec.get("decision_event_id") or (
                    (facts.get("done") or (None,))[0]),
                deny_reason=rec.get("deny_reason") if state == "denied" else None,
                server_gear=rec.get("server_gear"),
                recovered="result_only", sink=info,
                extra={"item_content_known": False},
            )
        else:
            info.update(mode="item_unknown", outcome="item_unknown")
            extra: dict[str, Any] = {
                "completion_recorded": False,
                "item_content_known": False,
                "decision_confirmable": False,
            }
            if rec.get("unconfirmable"):
                extra["legacy_event_id"] = rec.get("legacy_event_id")
                extra["legacy_event_type"] = rec.get("legacy_event_type")
            self._append_work_result(
                item, "item_unknown",
                decision_event_id=None,
                recovered="item_unknown", sink=info,
                extra=extra,
            )
        info["status"] = "recovered" if info.get("work_result_recorded") else "result_failed"
        self.state.catch_up(self.stream)
        return info

    def _recover_one(self, exclude: set[str]) -> Optional[dict[str, Any]]:
        """Slice 35: give at most one pulled-but-resultless peer item an outcome.

        Placement: at the end of every tick, after this tick's own decision and result,
        so the normal path is never delayed and a tick that just decided an item does
        not immediately retry it. One own-stream pass finds orphans; when there are none
        (the steady state) nothing else is read and nothing is written, so idle ticks
        do not grow the stream. Among several orphans the one least recently attempted
        by this process goes first (a discardable in-memory rotation, so one stuck item
        cannot starve the rest). Never raises, never fences.
        """
        try:
            orphans = [w for w in self._recovery_candidates()
                       if w not in exclude and w not in self._unconfirmable]
        except Exception as exc:
            return {"status": "skipped", "reason": f"own_stream_unreadable:{type(exc).__name__}"}
        if not orphans:
            return None
        attempts = getattr(self, "_recovery_attempts", None)
        if attempts is None:
            attempts = {}
            self._recovery_attempts = attempts
        clock = getattr(self, "_recovery_clock", 0) + 1
        self._recovery_clock = clock
        wid = min(orphans, key=lambda w: attempts.get(w, -1))  # stable: oldest first
        attempts[wid] = clock
        try:
            facts = self._recovery_facts(wid)
            item = self._recovered_item(wid, facts)
            if item is None:
                # slice 38: decide from content-free records; else explicit outcome.
                return self._recover_item_unknown(wid, facts)
            rec = self._recorded_decision(wid, facts, item)
            state = rec["state"]
            if state == "unknown":
                info = {"status": "skipped", "work_id": wid, "reason": rec.get("why")}
                if rec.get("unconfirmable"):
                    # slice 36: write one own-stream note per orphan.
                    # slice 37: then give it the explicit outcome "unconfirmable" so the
                    # result flows back. No decision, no audit write, not done/denied.
                    info["unconfirmable"] = True
                    info["legacy_event_id"] = rec.get("legacy_event_id")
                    info["mode"] = "unconfirmable"
                    info["outcome"] = "unconfirmable"
                    if not facts.get("noted"):
                        try:
                            self.stream.append("work.recovery.skipped", {
                                "body_id": self.body_id, "work_id": wid,
                                "reason": rec.get("why"),
                                "legacy_event_id": rec.get("legacy_event_id"),
                                "legacy_event_type": rec.get("legacy_event_type"),
                                "decided": False, "result_is_authorization": False,
                            })
                            info["note_recorded"] = True
                        except Exception:
                            info["note_recorded"] = False
                    self._append_work_result(
                        item, "unconfirmable",
                        decision_event_id=None,
                        recovered="unconfirmable", sink=info,
                        extra={
                            "completion_recorded": False,
                            "decision_confirmable": False,
                            "legacy_event_id": rec.get("legacy_event_id"),
                            "legacy_event_type": rec.get("legacy_event_type"),
                        },
                    )
                    if info.get("work_result_recorded"):
                        # slice 36: monotone, so remember it for this process and stop
                        # rescanning (the written result already ends the orphan; this
                        # only covers a stream someone later emptied).
                        self._unconfirmable.add(wid)
                        info["status"] = "recovered"
                    else:
                        # append failed: still an orphan, retried next tick. No fence.
                        info["status"] = "result_failed"
                    self.state.catch_up(self.stream)
                return info
            if state == "undecided":
                out = self._decide(item, 0)
                info: dict[str, Any] = {"work_id": wid, "mode": "redecided",
                                        "decision_status": out.get("status")}
                if out.get("status") in ("ok", "denied"):
                    self._record_peer_work_result_recovered(item, out, info)
                    info["status"] = "recovered" if info.get("work_result_recorded") else "result_failed"
                else:
                    # allowed, completion not recorded: the next tick finds the audit
                    # grant and writes an honest "unrecorded" outcome. Not "done".
                    info["status"] = "decided_unrecorded"
                self.state.catch_up(self.stream)
                return info
            outcome = {"denied": "denied", "done": "done", "unrecorded": "unrecorded"}[state]
            info = {"work_id": wid, "mode": "result_only", "outcome": outcome}
            self._append_work_result(
                item, outcome,
                decision_event_id=rec.get("decision_event_id") or (
                    (facts.get("done") or (None,))[0]),
                deny_reason=rec.get("deny_reason") if outcome == "denied" else None,
                server_gear=rec.get("server_gear"),
                recovered="result_only", sink=info,
            )
            info["status"] = "recovered" if info.get("work_result_recorded") else "result_failed"
            self.state.catch_up(self.stream)
            return info
        except Exception as exc:
            return {"status": "skipped", "work_id": wid, "reason": f"{type(exc).__name__}: {exc}"}

    def _record_peer_work_result_recovered(
        self, item: dict[str, Any], out: dict[str, Any], info: dict[str, Any]
    ) -> None:
        outcome = "done" if out.get("status") == "ok" else "denied"
        info["outcome"] = outcome
        self._append_work_result(
            item, outcome,
            decision_event_id=out.get("event_id"),
            deny_reason=out.get("reason") if outcome == "denied" else None,
            server_gear=out.get("server_gear"),
            recovered="redecided", sink=info,
        )

    def _deny_without_cross_check(self, item, action, claimed, applied) -> dict[str, Any]:
        """Slice 24/25: no audit cross-check -> server gear unknown -> deny.

        The denial is appended to this body's own stream as auth.decision (irreversible
        record). Denied is not fenced: the body keeps ticking.
        """
        decision = decide_authorization(server_gear=None, action=action, claimed_gear=claimed)
        auth_ev = self.stream.append(
            "auth.decision",
            {
                "body_id": self.body_id,
                "action": action,
                "item": {k: item[k] for k in item if k != "secret"},
                **decision.as_dict(),
                "server_gear_origin": "no_audit_cross_check",
            },
        )
        self.state.catch_up(self.stream)
        return {
            "status": "denied",
            "reason": decision.reason,
            "fenced": False,
            "applied": applied,
            "event_id": auth_ev.event_id,
            "decision": decision.as_dict(),
            "server_gear": None,
            "server_gear_display": "unknown",
            "server_gear_origin": "no_audit_cross_check",
        }

    def _audited_results(self, item, action, audited, decision_dict, applied) -> dict[str, Any]:
        """Slice 13: record WORK_DONE then POLL_OK in the segmented audit chain.

        The prototype performs no external side effect for the item; "work done" is only
        a claim in the audit trail. Therefore:
        - both WORK_DONE and POLL_OK recorded -> status "ok".
        - AUTH_DECISION(allowed) recorded but WORK_DONE not recorded
              -> status "result_unrecorded", reason "authorized_result_not_recorded".
        - WORK_DONE recorded but POLL_OK not recorded
              -> status "result_unrecorded", reason "work_done_recorded_poll_ok_missing".
        Never report "ok" unless the result is recorded. Not fenced; loop continues.
        Link: result events carry auth_event_id / auth_hash of the AUTH_DECISION.
        """
        ac = str(Path(__file__).resolve().parent.parent / "audit_chain")
        if ac not in sys.path:
            sys.path.insert(0, ac)
        from audited_decision import record_followup, WORK_DONE_EVENT_TYPE, POLL_OK_EVENT_TYPE

        appender = self.audit_decider.appender
        label = getattr(self.audit_decider, "gear_source_label", "api")
        link = {
            "body_id": self.body_id,
            "action": action,
            "item_id": item.get("id"),
            "server_gear": audited.server_gear,
            "auth_event_id": audited.audit_event_id,
            "auth_hash": audited.audit_hash,
        }
        work = record_followup(appender, WORK_DONE_EVENT_TYPE, link,
                               body_id=self.body_id, gear_source_label=label)
        poll = None
        if work.recorded:
            poll = record_followup(
                appender, POLL_OK_EVENT_TYPE,
                {**link, "work_event_id": work.event_id, "work_hash": work.event_hash},
                body_id=self.body_id, gear_source_label=label,
            )
        base = {
            "fenced": False,
            "applied": applied,
            "decision": decision_dict,
            "server_gear": audited.server_gear,
            "audit_event_id": audited.audit_event_id,
            "audit_recorded": True,
            "work_recorded": work.recorded,
            "work_event_id": work.event_id,
            "poll_recorded": bool(poll and poll.recorded),
            "poll_event_id": poll.event_id if poll else None,
        }
        if work.recorded and poll is not None and poll.recorded:
            return {**base, "status": "ok", "reason": "work_done", "event_id": work.event_id}
        if not work.recorded:
            reason = "authorized_result_not_recorded"
            err = work.error
        else:
            reason = "work_done_recorded_poll_ok_missing"
            err = poll.error if poll else None
        return {**base, "status": "result_unrecorded", "reason": reason,
                "event_id": work.event_id, "result_error": err}

    def run(self, ticks: int = 1) -> list[dict[str, Any]]:
        results = []
        for _ in range(int(ticks)):
            results.append(self.tick())
        return results
