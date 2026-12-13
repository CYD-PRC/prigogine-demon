"""Slice 23: multiple local bodies — open flow, no central fence.

Each LocalBody owns an append-only event stream, a discardable derived
checkpoint, and a local upstream spool. Bodies exchange only by reading
the *tail* of a peer's append-only stream and recording what happened into
their *own* stream. There is no shared must-load centre, no quorum, and no
global fence. A missing peer or missing upstream is a fluctuation recorded
locally; other bodies keep ticking.

Slice 27: work flows between local bodies. A body appends work.offer (with a work
id) to its own append-only stream. A peer that reads that tail takes the work into its
own local upstream and appends work.intake to its own stream. The same work id is taken
in at most once: the intake memory is the body's own irreversible stream (its own
work.intake records), not the discardable peer cursor and not a central ledger.
Intaken work is still authorized only by this body's audit-chain cross-checked server
gear; a gear carried in an offer is a claim. A missing peer loses nothing: the offer
stays in the sender's stream and is read when the peer is back.

Slice 28: no observation echo. A peer's peer.observed is never re-recorded as this
body's peer.observed. A peer's peer.absent (about some third body) is recorded as an
observation once per (peer, absent-about body): later peer.absent from that peer about
the same body are repetitions, not new flow. Other peer events are observed once per
peer event id. The memory of what was already observed is this body's own irreversible
stream (its own peer.observed records), not the discardable peer cursor. The cursor still
advances past skipped echoes; intake is unchanged; nothing fences.

Slice 29: absence edges. A body records peer.absent only when a peer goes from
present to absent; a continuing absence is not appended every tick. When the peer is
readable again, one peer.present is appended. The memory of the latest edge is this
body's own stream, not the discardable peer cursor. Upstream edges (upstream.absent /
upstream.present) are in BodyLoop. Observation rules of slice 28 are unchanged.

Slice 30: observe absence/recovery edges by the peer edge event's own id. A peer's
peer.absent / peer.present / upstream.absent / upstream.present is observed once per
(source peer, peer event id). The slice 28 lifetime dedup of peer.absent by
(peer, absent-about body) is dropped: a second absence after a recovery is a new
fluctuation and is observed once. The same peer edge event is never observed twice,
even if the discardable peer cursor is dropped. Peer peer.observed is still never
re-recorded (slice 28). pull_peers now reads this body's own stream once and derives
intake memory, observation memory and absence-edge memory from that single pass.

Slice 34: peer_work_intake is decided at most once. BodyLoop peeks the local spool,
appends work.pulled to this body's own stream, and only then drops the spool line. A
failed work.pulled leaves the spool unchanged and skips the decision (fluctuation).
A spool line whose work_id already has work.pulled is dropped without a second
decision. Re-queue of lost spool lines is unchanged (intaken, not queued, no pulled).

Slice 33: the result flows back. After the receiver decides on an item of origin
peer_work_intake (done or denied), it appends work.result to its own stream (BodyLoop).
The sender, reading the receiver's tail, appends work.result.seen to its own stream
once per result event; the dedup memory is the sender's own work.result.seen records.
A peer's work.result.seen is not re-observed (echo); work.result is never intaken as an
offer. A result is not an authorization; a gear in it is a claim. If the sender is
absent the result stays in the receiver's stream and is recognized when it is back.

Slice 24: authorization uses only the audit-chain cross-checked server gear
(optional audit_decider -> AuditedGearDecider.decide_from_chain). This body's
own stream is a local flow, not an authority: its gear.set is a recorded claim.
A peer's gear.set / claimed_gear is an observation. With no cross-checked server
gear the gear is unknown and authorization denies. self_authorize remains
unreachable. Denial is not a fence.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from .absence_edges import (
    AbsenceEdgeMemory,
    PEER_PRESENT_KIND,
)
from .body_loop import BodyLoop, FileUpstream
from .derived_state import DerivedState
from .event_stream import Event, EventStream, EventStreamIntegrityError


PEER_ABSENT_KIND = "peer.absent"
PEER_OBSERVED_KIND = "peer.observed"
AUDIT_AUTHORITY_CLAIM_KIND = "audit.authority_claim"  # slice 26
WORK_OFFER_KIND = "work.offer"  # slice 27: sender's irreversible offer
WORK_INTAKE_KIND = "work.intake"  # slice 27: receiver's irreversible intake
WORK_PULLED_KIND = "work.pulled"  # slice 27: receiver's loop pulled intaken work
WORK_RESULT_KIND = "work.result"  # slice 33: receiver's irreversible result
WORK_RESULT_SEEN_KIND = "work.result.seen"  # slice 33: sender recognized a result
WORK_REVIEW_REQUIRED_KIND = "work.review.required"  # R5: manual sender follow-up
WORK_REVIEW_RESOLVED_KIND = "work.review.resolved"  # R7: explicit human resolution
REVIEW_OUTCOMES = frozenset({"unconfirmable", "item_unknown"})

# slice 28: peer events that are themselves peer-exchange bookkeeping.
# Result recognition and review lifecycle records never echo or intake.
ECHO_KINDS = frozenset({
    PEER_OBSERVED_KIND, WORK_RESULT_SEEN_KIND,
    WORK_REVIEW_REQUIRED_KIND, WORK_REVIEW_RESOLVED_KIND,
})


def _norm_work_id(value: Any) -> Optional[str]:
    """Normalize a work id. None / empty / bool / container -> None (no work id)."""
    if value is None or isinstance(value, (bool, dict, list, tuple, set)):
        return None
    text = str(value).strip()
    return text or None


def _peer_work_offer_id(event: Event) -> Optional[str]:
    """Work id of a peer work.offer. Body streams use kind 'work.offer'; tolerate an
    upstream-style item {'kind': 'work.offer'} appended under another kind."""
    payload = event.payload if isinstance(event.payload, dict) else {}
    if event.kind in (WORK_RESULT_KIND, WORK_RESULT_SEEN_KIND,
                      WORK_REVIEW_REQUIRED_KIND, WORK_REVIEW_RESOLVED_KIND):
        return None  # results, recognition and review lifecycle records are never offers
    if event.kind == WORK_OFFER_KIND or payload.get("kind") == WORK_OFFER_KIND:
        return _norm_work_id(payload.get("work_id", payload.get("id")))
    return None


def _is_work_result(event: Event) -> bool:
    """Slice 33: a peer's work.result (the receiver's irreversible result of intaken work)."""
    payload = event.payload if isinstance(event.payload, dict) else {}
    return event.kind == WORK_RESULT_KIND or (
        event.kind != WORK_RESULT_SEEN_KIND and payload.get("kind") == WORK_RESULT_KIND
    )


def _feed_result_seen_memory(seen: set[tuple[str, str]], event: Event) -> None:
    """Slice 33: own work.result.seen records -> (source peer, result event id) seen."""
    if event.kind != WORK_RESULT_SEEN_KIND:
        return
    payload = event.payload if isinstance(event.payload, dict) else {}
    rid = payload.get("result_event_id")
    if rid is not None:
        seen.add((str(payload.get("result_peer_id")), str(rid)))


def _feed_review_required_memory(seen: set[tuple[str, str]], event: Event) -> None:
    """R5: own review records dedup by (source peer, source result event id)."""
    if event.kind != WORK_REVIEW_REQUIRED_KIND:
        return
    payload = event.payload if isinstance(event.payload, dict) else {}
    rid = payload.get("result_event_id")
    if rid is not None:
        seen.add((str(payload.get("result_peer_id")), str(rid)))


def _feed_review_candidate(candidates: dict, event: Event) -> None:
    """R6: old seen events that may need a review even when peers are not reread."""
    if event.kind != WORK_RESULT_SEEN_KIND:
        return
    payload = event.payload if isinstance(event.payload, dict) else {}
    if payload.get("outcome") not in REVIEW_OUTCOMES:
        return
    rid = payload.get("result_event_id")
    peer = payload.get("result_peer_id")
    if rid is not None and peer is not None:
        candidates[(str(peer), str(rid))] = payload


class PeerAbsent(Exception):
    """Peer stream root is not readable as an append-only segment store."""


@dataclass(frozen=True)
class PeerRef:
    peer_id: str
    stream_root: Path


def _segment_index(path: Path) -> int:
    name = path.name
    return int(name[len("segment-") : -len(".jsonl")])


def list_peer_segment_paths(stream_root: Path) -> list[Path]:
    """List peer segment files. Does not create directories or files."""
    segments = Path(stream_root) / "segments"
    if not segments.is_dir():
        raise PeerAbsent(f"peer segments missing: {segments}")
    paths = [
        p
        for p in segments.iterdir()
        if p.is_file() and p.name.startswith("segment-") and p.name.endswith(".jsonl")
    ]
    if not paths:
        # slice 32: an empty segments dir carries no stream -> absence, not presence.
        # A newborn body's store has an empty segment-000001.jsonl (create_store),
        # so it is present with an empty tail.
        raise PeerAbsent(f"peer segments empty, no stream: {segments}")
    return sorted(paths, key=_segment_index)


def iter_peer_events(
    stream_root: Path,
    *,
    after_event_id: Optional[str] = None,
    from_byte_offsets: Optional[dict[str, int]] = None,
) -> Iterator[tuple[Event, str, int]]:
    """Read-only streaming read of a peer's event stream.

    Never calls mkdir, never touches files, never Path.read_text() on a segment.
    Raises PeerAbsent when the peer store is not there.
    """
    paths = list_peer_segment_paths(stream_root)
    skip = after_event_id is not None
    offsets = dict(from_byte_offsets or {})

    for path in paths:
        start = int(offsets.get(path.name, 0))
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise PeerAbsent(f"peer segment unreadable: {path}: {exc}") from exc
        if start > size:
            # Cursor past EOF: local cursor is discardable; treat as empty tail.
            continue
        with open(path, "rb") as fh:
            if start:
                fh.seek(start)
            while True:
                line_start = fh.tell()
                line = fh.readline()
                if not line:
                    break
                offset_after = fh.tell()
                if not line.endswith(b"\n"):
                    raise EventStreamIntegrityError(path, line_start, "stream_torn_tail")
                try:
                    text = line.decode("utf-8").strip()
                except UnicodeDecodeError as exc:
                    raise EventStreamIntegrityError(path, line_start, "stream_invalid_utf8") from exc
                if not text:
                    continue
                try:
                    data = json.loads(text)
                except ValueError as exc:
                    raise EventStreamIntegrityError(path, line_start, "stream_invalid_json") from exc
                try:
                    event = Event.from_dict(data)
                except (KeyError, TypeError, ValueError) as exc:
                    raise EventStreamIntegrityError(path, line_start, "stream_invalid_event") from exc
                if skip:
                    if event.event_id == after_event_id:
                        skip = False
                    continue
                yield event, path.name, offset_after


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, dict) else {}


def _save_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=".peer-cur-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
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
class LocalBody:
    """One local body: own stream, own upstream, peer-tail exchange, own auth."""

    root: Path
    body_id: str
    peers: list[PeerRef] = field(default_factory=list)
    audit_decider: Any = None

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.stream = EventStream(self.root / "stream")
        # slice 24: this body's own stream cannot set the server gear.
        self.state = DerivedState(self.root / "checkpoint.json", stream_gear_is_claim=True)
        self.spool_path = self.root / "spool.jsonl"
        self.upstream = FileUpstream(self.spool_path)
        self.peer_cursors_path = self.root / "peer_cursors.json"
        self.loop = BodyLoop(
            self.stream,
            self.state,
            self.upstream,
            body_id=self.body_id,
            audit_decider=self.audit_decider,
            local_body_stream=True,
        )
        self.side_current = None  # slice 24: set by bind_audit
        self._review_index = None  # R8: discardable resolution index, never authority
        self.audit_writer_role = None  # slice 26
        if self.audit_decider is not None:  # slice 26: constructed already bound
            self._use_body_role_audit()

    # --- peer cursors (discardable local derived state) ---------------

    def _peer_cursors(self) -> dict[str, Any]:
        return _load_json(self.peer_cursors_path)

    def _save_peer_cursors(self, cursors: dict[str, Any]) -> None:
        _save_json_atomic(self.peer_cursors_path, cursors)

    def discard_peer_cursors(self) -> None:
        """Local cursor cache may be dropped; flow can rebuild from peers."""
        try:
            self.peer_cursors_path.unlink()
        except FileNotFoundError:
            pass

    # --- peer exchange ------------------------------------------------

    def pull_peers(self) -> list[dict[str, Any]]:
        """Run peer scanning and all own-stream writes in one tick critical section.

        Lock order is tick lock -> EventStream write lock. The tick lock is reentrant,
        so LocalBody.tick and human review can compose it without reversing the order.
        """
        with self.loop._tick_lock:
            return self._pull_peers_unlocked()

    def _pull_peers_unlocked(self) -> list[dict[str, Any]]:
        """Incremental read of each peer's new tail; record into *own* stream.

        Missing peer -> append peer.absent only on the absence edge (slice 29),
        continue (not fenced). Peer readable again after a recorded absence ->
        append one peer.present.
        Observed peer events -> append peer.observed (never apply peer gear).
        """
        cursors = self._peer_cursors()
        results: list[dict[str, Any]] = []
        # slice 30: one streaming pass over this body's own stream derives all three
        # own-stream memories used while reading peers:
        #   - slice 27 intake memory + local-upstream backlog
        #   - slice 28 observation memory
        #   - slice 29 absence-edge memory (latest own peer.absent / peer.present per peer)
        # None of them is the discardable peer cursor.
        try:
            mem = self._own_stream_pull_memory()
        except EventStreamIntegrityError as exc:
            # Own history is unconfirmable: do not ingest, requeue or advance cursors.
            return [{
                "peer_id": None, "status": "continue",
                "reason": "own_stream_unreadable", "stream_error": exc.kind,
                "fenced": False,
            }]
        self._intake_ctx = mem["work"]
        self._obs_mem = mem["observation"]
        self._edge_mem = mem["edges"]
        self._result_seen_mem = mem["results_seen"]  # slice 33: own-stream memory
        self._review_required_mem = mem["reviews_required"]  # R5
        backfill = self._backfill_review_required(mem["review_candidates"])  # R6

        for peer in self.peers:
            cursors, result = self._pull_one_peer(peer, cursors)
            results.append(result)

        # slice 27: intaken work that is neither queued nor pulled -> re-queue locally.
        requeued = self._requeue_intake_backlog()
        if requeued and results:
            results[0] = {**results[0], "requeued_intake_backlog": requeued}
        if backfill["created"] or backfill["errors"]:
            results.insert(0, {
                "peer_id": None,
                "status": "continue" if backfill["errors"] else "ok",
                "reason": "review_backfill",
                "reviews_created": backfill["created"],
                "errors": backfill["errors"],
                "fenced": False,
            })

        self._save_peer_cursors(cursors)
        # Apply any peer.* events we just wrote into derived state.
        self.state.catch_up(self.stream)
        return results

    def _pull_one_peer(
        self, peer: PeerRef, cursors: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        cur = dict(cursors.get(peer.peer_id) or {})
        offsets = dict(cur.get("byte_offsets") or {})
        after_id = cur.get("last_event_id")
        # Prefer byte offsets when present (same pattern as DerivedState.catch_up).
        use_offsets = offsets if offsets else None
        use_after = None if use_offsets else after_id

        try:
            observed = 0
            intaken: list[str] = []
            duplicate_offers = 0
            last_id = after_id
            intake_error = False
            results_seen: list[str] = []  # slice 33
            duplicate_results = 0
            result_seen_error = False
            new_offsets = dict(offsets)
            prev_offsets = dict(offsets)
            echo_skipped = 0
            already_observed = 0
            obs_mem = getattr(self, "_obs_mem", None)
            if obs_mem is None:
                obs_mem = self._own_stream_observation_memory()
                self._obs_mem = obs_mem
            for event, segment_name, offset_after in iter_peer_events(
                peer.stream_root,
                after_event_id=use_after,
                from_byte_offsets=use_offsets,
            ):
                if last_id and event.event_id == last_id:
                    prev_offsets = dict(new_offsets)
                    new_offsets[segment_name] = int(offset_after)
                    continue
                # Record observation only — never import peer server_gear.
                payload = {
                    "peer_id": peer.peer_id,
                    "peer_event_id": event.event_id,
                    "peer_kind": event.kind,
                    "peer_ts": event.ts,
                }
                # Surface claimed / reported gear fields as *claims*, not authority.
                if "server_gear" in event.payload:
                    payload["peer_claimed_server_gear"] = event.payload.get("server_gear")
                if "claimed_gear" in event.payload:
                    payload["peer_claimed_gear"] = event.payload.get("claimed_gear")
                if event.kind in ("gear.set", "auth.decision", "work.done", "upstream.absent", "peer.absent"):
                    payload["peer_kind_class"] = event.kind
                # slice 28: do not re-record echoes; observe each peer event once.
                decision = self._observation_decision(peer, event, obs_mem)
                if decision == "observe":
                    if event.kind in (PEER_ABSENT_KIND, PEER_PRESENT_KIND):
                        # which body the peer's own edge is about (informational)
                        payload["peer_edge_about"] = (event.payload or {}).get("peer_id")
                    if event.kind == PEER_ABSENT_KIND:
                        payload["peer_absent_about"] = (event.payload or {}).get("peer_id")
                    self.stream.append(PEER_OBSERVED_KIND, payload)
                    observed += 1
                    # slice 30: memory key is the peer event's own id, also for edges.
                    obs_mem["peer_events"].add((str(peer.peer_id), str(event.event_id)))
                elif decision == "echo":
                    echo_skipped += 1
                else:
                    already_observed += 1
                wid = _peer_work_offer_id(event)  # slice 27
                if wid is not None:
                    outcome = self._intake_peer_offer(peer, event, wid)
                    if outcome == "intaken":
                        intaken.append(wid)
                    elif outcome == "duplicate":
                        duplicate_offers += 1
                    elif outcome == "error":
                        # Could not record work.intake: keep the cursor before this
                        # offer so the next pull retries it. No intake, no fence.
                        intake_error = True
                        new_offsets = prev_offsets
                        break
                # slice 33: a peer's work.result addressed to this body -> one
                # work.result.seen in this body's own stream per result event.
                if _is_work_result(event):
                    outcome = self._see_peer_work_result(peer, event)
                    if outcome == "seen":
                        results_seen.append(event.event_id)
                    elif outcome == "duplicate":
                        duplicate_results += 1
                    elif outcome == "error":
                        # could not record work.result.seen: keep the cursor before
                        # this result so the next pull retries it. Nothing is lost.
                        result_seen_error = True
                        new_offsets = prev_offsets
                        break
                prev_offsets = dict(new_offsets)
                last_id = event.event_id
                new_offsets[segment_name] = int(offset_after)

            cursors[peer.peer_id] = {
                "last_event_id": last_id,
                "byte_offsets": new_offsets,
                "last_ok_ts": time.time(),
            }
            # slice 29: peer is back after a recorded absence -> one peer.present edge.
            present_ev = None
            edges = self._edge_memory()
            if edges.note_peer_present(peer.peer_id):
                try:
                    present_ev = self.stream.append(
                        PEER_PRESENT_KIND,
                        {"body_id": self.body_id, "peer_id": peer.peer_id,
                         "ts_local": time.time(), "edge": "end"},
                    )
                except Exception:
                    edges.peers[str(peer.peer_id)] = PEER_ABSENT_KIND  # not recorded
            return cursors, {
                "peer_id": peer.peer_id,
                "status": "ok",
                "reason": "peer_tail_read",
                "presence_edge_recorded": present_ev is not None,
                "observed": observed,
                "intaken": intaken,
                "duplicate_offers_skipped": duplicate_offers,
                "echo_skipped": echo_skipped,
                "already_observed_skipped": already_observed,
                "intake_error": intake_error,
                "results_seen": results_seen,
                "duplicate_results_skipped": duplicate_results,
                "result_seen_error": result_seen_error,
                "fenced": False,
            }
        except PeerAbsent as exc:
            return cursors, self._record_peer_absence_edge(peer, str(exc))
        except EventStreamIntegrityError as exc:
            # Corruption is not peer absence and must not advance the peer cursor.
            return cursors, {
                "peer_id": peer.peer_id, "status": "continue",
                "reason": "peer_stream_unreadable", "detail": exc.kind,
                "fenced": False,
            }
        except OSError as exc:
            return cursors, self._record_peer_absence_edge(peer, f"OSError: {exc}")

    # --- slice 29: absence edges ----------------------------------------

    def _edge_memory(self) -> AbsenceEdgeMemory:
        edges = getattr(self, "_edge_mem", None)
        if edges is None:
            edges = AbsenceEdgeMemory(self.stream)
            self._edge_mem = edges
        return edges

    def _record_peer_absence_edge(self, peer: PeerRef, detail: str) -> dict[str, Any]:
        """Peer missing this pull. Append peer.absent only if this is a new absence
        edge (own stream's latest peer edge for this peer is not peer.absent).
        A continuing absence is not re-recorded every tick. Never fences.
        Keep previous cursor; absence does not reset memory of past tails.
        """
        edges = self._edge_memory()
        ev = None
        if edges.note_peer_absent(peer.peer_id):
            ev = self.stream.append(
                PEER_ABSENT_KIND,
                {
                    "body_id": self.body_id,
                    "peer_id": peer.peer_id,
                    "detail": detail,
                    "ts_local": time.time(),
                    "edge": "begin",
                },
            )
        return {
            "peer_id": peer.peer_id,
            "status": "continue",
            "reason": "peer_absent",
            "fenced": False,
            "event_id": ev.event_id if ev is not None else None,
            "absence_edge_recorded": ev is not None,
            "detail": detail,
        }

    # --- slice 27: work flowing between bodies --------------------------

    def offer_work(
        self,
        work_id: Any,
        *,
        action: str = "observe",
        claimed_gear: Any = None,
        detail: Optional[dict[str, Any]] = None,
    ) -> Event:
        """Append one offer in the same tick critical section used by other writers."""
        with self.loop._tick_lock:
            return self._offer_work_unlocked(
                work_id, action=action, claimed_gear=claimed_gear, detail=detail,
            )

    def _offer_work_unlocked(
        self,
        work_id: Any,
        *,
        action: str = "observe",
        claimed_gear: Any = None,
        detail: Optional[dict[str, Any]] = None,
    ) -> Event:
        """Append work.offer to *this* body's own append-only stream.

        The offer is an irreversible record here. It is not delivered by a centre:
        peers find it by reading this stream's tail. A gear put in the offer is a
        claim (claim_only) and never authorizes the receiver.
        """
        wid = _norm_work_id(work_id)
        if wid is None:
            raise ValueError("work.offer needs a non-empty work id")
        payload: dict[str, Any] = {
            "work_id": wid,
            "from_body": self.body_id,
            "action": str(action),
            "claim_only": True,
        }
        if claimed_gear is not None:
            payload["claimed_gear"] = claimed_gear
        if detail:
            payload["detail"] = dict(detail)
        ev = self.stream.append(WORK_OFFER_KIND, payload)
        self.state.catch_up(self.stream)
        return ev

    def _review_signature(self) -> tuple:
        """Read-only identity of the stream used to validate the discardable index."""
        signature = []
        for path in self.stream._segment_paths():
            stat = path.stat()
            signature.append((path.name, stat.st_dev, stat.st_ino,
                              stat.st_size, stat.st_mtime_ns))
        return tuple(signature)

    @staticmethod
    def _review_parts_valid(parts: dict) -> bool:
        if set(parts) != {"review", "resolved", "offer"}:
            return False
        review = parts.get("review")
        resolved = parts.get("resolved")
        offer = parts.get("offer")
        if review is not None and review.kind != WORK_REVIEW_REQUIRED_KIND:
            return False
        if resolved is not None:
            if resolved.kind != WORK_REVIEW_RESOLVED_KIND:
                return False
            if resolved.payload.get("status") not in ("closed", "reoffered"):
                return False
        if offer is not None and offer.kind != WORK_OFFER_KIND:
            return False
        return True

    def _review_parts(self, target: str) -> dict:
        """Return review/resolution/offer from a validated discardable index or stream."""
        cached = self._review_index
        if cached is not None:
            signature, entries = cached
            if signature == self._review_signature() and target in entries:
                parts = entries[target]
                if self._review_parts_valid(parts):
                    return parts
            self._review_index = None

        # A full rescan is required only when the index is missing, stale or suspect.
        for _attempt in range(2):
            signature = self._review_signature()
            entries = {}
            for event, _seg, _off in self.stream.iter_events():
                payload = event.payload if isinstance(event.payload, dict) else {}
                if event.kind == WORK_REVIEW_REQUIRED_KIND:
                    key = event.event_id
                elif event.kind == WORK_REVIEW_RESOLVED_KIND:
                    key = str(payload.get("review_event_id"))
                elif event.kind == WORK_OFFER_KIND and payload.get("review_event_id") is not None:
                    key = str(payload.get("review_event_id"))
                else:
                    continue
                parts = entries.setdefault(key, {"review": None, "resolved": None, "offer": None})
                if event.kind == WORK_REVIEW_REQUIRED_KIND:
                    parts["review"] = event
                elif event.kind == WORK_REVIEW_RESOLVED_KIND:
                    parts["resolved"] = event
                else:
                    parts["offer"] = event
            if signature == self._review_signature():
                self._review_index = (signature, entries)
                return entries.get(target, {"review": None, "resolved": None, "offer": None})
            self._review_index = None
        raise EventStreamIntegrityError(self.stream.root, 0, "review_index_changed_during_scan")

    def human_resolve_review(
        self,
        review_event_id: str,
        resolution: str,
        *,
        action: Optional[str] = None,
        claimed_gear: Any = None,
    ) -> dict[str, Any]:
        """Serialize the complete human decision with ticks on the same stream root.

        The lock is process-local and shared by all LocalBody/BodyLoop objects for this
        root. Separate processes still require the one-writer/one-operator discipline.
        """
        with self.loop._tick_lock:
            return self._human_resolve_review_unlocked(
                review_event_id, resolution, action=action, claimed_gear=claimed_gear,
            )

    def _human_resolve_review_unlocked(
        self,
        review_event_id: str,
        resolution: str,
        *,
        action: Optional[str] = None,
        claimed_gear: Any = None,
    ) -> dict[str, Any]:
        """Explicitly close or reoffer one pending human-review record, at most once.

        This method is never called automatically by a tick. The human_initiated field
        is a process-local role label, not OS/cryptographic identity. A reoffer creates
        a new work id and still requires every receiver's own server-gear authorization.
        """
        target = str(review_event_id or "").strip()
        if not target or resolution not in ("close", "reoffer"):
            return {"status": "invalid_request", "fenced": False}
        parts = self._review_parts(target)
        review = parts["review"]
        resolved = parts["resolved"]
        existing_offer = parts["offer"]
        if review is None:
            return {"status": "not_found", "review_event_id": target, "fenced": False}
        if resolved is not None:
            payload = resolved.payload
            return {
                "status": "already_resolved",
                "resolution": payload.get("status"),
                "review_event_id": target,
                "resolution_event_id": resolved.event_id,
                "new_work_id": payload.get("new_work_id"),
                "fenced": False,
            }
        original_work_id = _norm_work_id(review.payload.get("work_id"))
        if resolution == "close" and existing_offer is not None:
            return {"status": "invalid_request", "reason": "reoffer_already_started",
                    "fenced": False}
        if resolution == "reoffer" and existing_offer is None:
            if original_work_id is None:
                return {"status": "invalid_request", "reason": "review_work_id_unknown",
                        "fenced": False}
            if action is None or not str(action).strip():
                return {"status": "invalid_request", "reason": "explicit_action_required",
                        "fenced": False}

        new_work_id = None
        offer_event_id = None
        if resolution == "reoffer":
            if existing_offer is None:
                # Deterministic id makes the offer/resolution crash window retry-safe.
                new_work_id = f"{original_work_id}:reoffer:{target}"
                offer_payload = {
                    "work_id": new_work_id,
                    "from_body": self.body_id,
                    "action": str(action).strip(),
                    "claim_only": True,
                    "retry_of": original_work_id,
                    "review_event_id": target,
                    "human_initiated": True,
                    "manual_reoffer": True,
                    "result_is_authorization": False,
                }
                if claimed_gear is not None:
                    offer_payload["claimed_gear"] = claimed_gear
                try:
                    existing_offer = self.stream.append(WORK_OFFER_KIND, offer_payload)
                    self.state.catch_up(self.stream)
                except Exception as exc:
                    return {"status": "error", "stage": "offer",
                            "error": type(exc).__name__, "fenced": False}
            new_work_id = existing_offer.payload.get("work_id")
            offer_event_id = existing_offer.event_id

        resolution_payload = {
            "body_id": self.body_id,
            "work_id": original_work_id,
            "review_event_id": target,
            "status": "closed" if resolution == "close" else "reoffered",
            "human_initiated": True,
            "automatic": False,
            "result_is_authorization": False,
            "fenced": False,
        }
        if resolution == "reoffer":
            resolution_payload["new_work_id"] = new_work_id
            resolution_payload["offer_event_id"] = offer_event_id
        try:
            resolved = self.stream.append(WORK_REVIEW_RESOLVED_KIND, resolution_payload)
            self.state.catch_up(self.stream)
        except Exception as exc:
            return {"status": "error", "stage": "resolution",
                    "error": type(exc).__name__, "new_work_id": new_work_id,
                    "offer_event_id": offer_event_id, "fenced": False}
        result = {
            "status": "closed" if resolution == "close" else "reoffered",
            "review_event_id": target,
            "resolution_event_id": resolved.event_id,
            "fenced": False,
        }
        if resolution == "reoffer":
            result["new_work_id"] = new_work_id
            result["offer_event_id"] = offer_event_id
        return result

    def _read_spool_ids(self) -> set[str]:
        """Work ids currently queued in this body's local upstream spool (read-only)."""
        ids: set[str] = set()
        if not self.spool_path.exists():
            return ids
        with open(self.spool_path, "rb") as fh:
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if isinstance(item, dict) and item.get("origin") == "peer_work_intake":
                    wid = _norm_work_id(item.get("work_id"))
                    if wid is not None:
                        ids.add(wid)
        return ids

    def _own_stream_observation_memory(self) -> dict[str, Any]:
        """Slice 28: what this body already recorded as peer.observed, from its *own*
        append-only stream (streaming, line by line).

        - peer_events: (source peer id, peer event id) already observed.
        Slice 30: this includes observed peer absence/recovery edges. The slice 28
        lifetime key (source peer, absent-about body) is gone, so a later absence edge
        of the same peer about the same body is a new peer event and is observed once.
        The peer cursor is a discardable cache and is not consulted.
        """
        return self._own_stream_pull_memory()["observation"]

    def _feed_observation_memory(self, mem: dict[str, Any], event: Event) -> None:
        if event.kind != PEER_OBSERVED_KIND:
            return
        payload = event.payload if isinstance(event.payload, dict) else {}
        peid = payload.get("peer_event_id")
        if peid is not None:
            mem["peer_events"].add((str(payload.get("peer_id")), str(peid)))

    def _own_stream_pull_memory(self) -> dict[str, Any]:
        """Slice 30: one streaming pass over this body's own stream -> the memories
        pull_peers needs: intake/backlog ("work"), observation ("observation") and
        absence edges ("edges"). All are derived from the irreversible own stream;
        none is a central ledger.
        """
        obs_mem: dict[str, Any] = {"peer_events": set()}
        edges = AbsenceEdgeMemory(self.stream, load=False)
        intaken: dict[str, dict[str, Any]] = {}
        handled: set[str] = set()
        results_seen: set[tuple[str, str]] = set()  # slice 33
        reviews_required: set[tuple[str, str]] = set()  # R5
        review_candidates: dict = {}  # R6: own-seen backfill candidates
        # No new error handling here: if this body's own stream cannot be read, the
        # error propagates as it did for the slice 27 intake-memory read before.
        for event, _seg, _off in self.stream.iter_events():
            self._feed_observation_memory(obs_mem, event)
            edges.feed(event)
            self._feed_work_facts(intaken, handled, event)
            _feed_result_seen_memory(results_seen, event)
            _feed_review_required_memory(reviews_required, event)
            _feed_review_candidate(review_candidates, event)
        work = {"intaken": intaken, "handled": handled, "queued": self._read_spool_ids()}
        return {"work": work, "observation": obs_mem, "edges": edges,
                "results_seen": results_seen, "reviews_required": reviews_required,
                "review_candidates": review_candidates}

    def _observation_decision(
        self, peer: PeerRef, event: Event, mem: dict[str, Any]
    ) -> str:
        """Slice 28/30: "observe" | "echo" | "already_observed".

        Slice 30: keyed only by (source peer, peer event id), for absence/recovery
        edges too. A peer's second peer.absent about the same body (after a recovery)
        has a new event id and is observed once.
        """
        if event.kind in ECHO_KINDS:
            return "echo"
        key = (str(peer.peer_id), str(event.event_id))
        if key in mem["peer_events"]:
            return "already_observed"
        return "observe"

    def _own_stream_work_facts(self) -> dict[str, Any]:
        """Derive intake memory and local-upstream backlog from this body's *own*
        append-only stream (streaming, line by line).

        - intaken: work ids with a work.intake in own stream. This is the idempotency
          memory. The peer cursor is a discardable cache and is not consulted.
        - handled: work ids whose upstream item this body's loop committed as pulled,
          recorded in own stream as work.pulled (origin == peer_work_intake). Slice 34:
          work.pulled is appended *before* the spool line is dropped, and is the
          irreversible once-only memory; a decision happens only after that append.
        - queued: work ids still sitting in the local upstream spool.
        backlog = intaken - handled - queued: intaken but neither queued nor pulled
        (e.g. crash between work.intake and the spool append, or a lost spool). Those
        are re-queued locally from own-stream memory; nothing central is consulted.
        """
        intaken: dict[str, dict[str, Any]] = {}
        handled: set[str] = set()
        for event, _seg, _off in self.stream.iter_events():
            self._feed_work_facts(intaken, handled, event)
        queued = self._read_spool_ids()
        return {"intaken": intaken, "handled": handled, "queued": queued}

    @staticmethod
    def _feed_work_facts(
        intaken: dict[str, dict[str, Any]], handled: set[str], event: Event
    ) -> None:
        payload = event.payload if isinstance(event.payload, dict) else {}
        if event.kind == WORK_INTAKE_KIND:
            wid = _norm_work_id(payload.get("work_id"))
            if wid is not None and wid not in intaken:
                intaken[wid] = payload
        elif event.kind == WORK_PULLED_KIND:
            if payload.get("origin") == "peer_work_intake":
                wid = _norm_work_id(payload.get("work_id"))
                if wid is not None:
                    handled.add(wid)

    @staticmethod
    def _upstream_item(wid: str, intake_payload: dict[str, Any]) -> dict[str, Any]:
        item = {
            "id": wid,
            "work_id": wid,
            "action": str(intake_payload.get("action") or "observe"),
            "origin": "peer_work_intake",
            "from_peer": intake_payload.get("from_peer"),
            "offer_event_id": intake_payload.get("offer_event_id"),
        }
        if intake_payload.get("offer_from_body") is not None:  # slice 33
            item["offer_from_body"] = intake_payload.get("offer_from_body")
        if "offer_claimed_gear" in intake_payload:
            # claim only: BodyLoop records claimed_gear and never authorizes from it
            item["claimed_gear"] = intake_payload.get("offer_claimed_gear")
        return item

    def _intake_peer_offer(self, peer: PeerRef, event: Event, wid: str) -> str:
        """Take one peer work.offer into this body's local upstream, at most once.

        Returns "intaken", "duplicate" or "error". Never fences, never raises.
        Order: append work.intake to own stream first (irreversible memory), then
        append to the local upstream spool. A crash in between leaves a backlog that
        the next pull_peers re-queues from own-stream memory.
        """
        ctx = getattr(self, "_intake_ctx", None)
        if ctx is None:
            ctx = self._own_stream_work_facts()
            self._intake_ctx = ctx
        if wid in ctx["intaken"]:
            return "duplicate"
        offer = event.payload if isinstance(event.payload, dict) else {}
        intake_payload: dict[str, Any] = {
            "work_id": wid,
            "body_id": self.body_id,
            "from_peer": peer.peer_id,
            "offer_event_id": event.event_id,
            "action": str(offer.get("action") or "observe"),
            "authorization": "own_cross_checked_server_gear_only",
        }
        if offer.get("from_body") is not None:  # slice 33: offering body named in the offer
            intake_payload["offer_from_body"] = str(offer.get("from_body"))
        # Any gear the offer carries is a claim of the offering peer.
        if "claimed_gear" in offer:
            intake_payload["offer_claimed_gear"] = offer.get("claimed_gear")
        elif "server_gear" in offer:
            intake_payload["offer_claimed_gear"] = offer.get("server_gear")
        if "offer_claimed_gear" in intake_payload:
            intake_payload["offer_gear_is_claim"] = True
        try:
            self.stream.append(WORK_INTAKE_KIND, intake_payload)
        except Exception:
            return "error"
        ctx["intaken"][wid] = intake_payload
        try:
            self.enqueue(self._upstream_item(wid, intake_payload))
            ctx["queued"].add(wid)
        except Exception:
            pass  # backlog; re-queued from own stream on a later pull
        return "intaken"

    def _backfill_review_required(self, candidates: dict) -> dict:
        """R6: backfill from own seen records before any peer-tail read.

        No peer cursor is consulted or advanced. A failed append is retried on the
        next pull; other candidates and other peers continue to flow.
        """
        created = []
        errors = []
        for key in sorted(candidates):
            if key in self._review_required_mem:
                continue
            payload = candidates[key]
            outcome = payload.get("outcome")
            review_payload = {
                "body_id": self.body_id,
                "work_id": _norm_work_id(payload.get("work_id")),
                "outcome": outcome,
                "status": "pending_human_review",
                "manual_review_required": True,
                "automatic_reoffer": False,
                "review_reason": ("decision_unconfirmable" if outcome == "unconfirmable"
                                  else "work_item_unknown"),
                "result_peer_id": key[0],
                "result_event_id": key[1],
                "result_is_authorization": False,
                "fenced": False,
            }
            try:
                self.stream.append(WORK_REVIEW_REQUIRED_KIND, review_payload)
            except Exception as exc:
                errors.append({"result_peer_id": key[0], "result_event_id": key[1],
                               "error": type(exc).__name__})
                continue
            self._review_required_mem.add(key)
            created.append(key[1])
        return {"created": created, "errors": errors}

    def _see_peer_work_result(self, peer: PeerRef, event: Event) -> str:
        """Slice 33: recognize one peer work.result addressed to this body, once.

        Returns "seen" (work.result.seen appended to own stream), "duplicate" (this
        result event was already recognized), "not_for_me" or "error". Never fences,
        never raises, never intakes: a result is not an offer and not an authorization.
        Addressed to this body: the result's from_peer (the offering body recorded at
        intake) is this body, or the offer's from_body is this body.
        Dedup memory: this body's own work.result.seen records, not the peer cursor.
        """
        payload = event.payload if isinstance(event.payload, dict) else {}
        me = str(self.body_id)
        targets = {
            str(v) for v in (payload.get("from_peer"), payload.get("offer_from_body"))
            if v is not None
        }
        if me not in targets:
            return "not_for_me"
        outcome = payload.get("outcome")
        wid = _norm_work_id(payload.get("work_id"))
        mem = getattr(self, "_result_seen_mem", None)
        review_mem = getattr(self, "_review_required_mem", None)
        if mem is None or (outcome in REVIEW_OUTCOMES and review_mem is None):
            all_mem = self._own_stream_pull_memory()
            if mem is None:
                mem = all_mem["results_seen"]
                self._result_seen_mem = mem
            if review_mem is None:
                review_mem = all_mem["reviews_required"]
                self._review_required_mem = review_mem
        key = (str(peer.peer_id), str(event.event_id))
        if outcome in REVIEW_OUTCOMES and key not in review_mem:
            # Review first, seen second. If seen fails, the peer cursor retries the
            # result; this own-stream record prevents a duplicate review on that retry.
            review_payload = {
                "body_id": self.body_id,
                "work_id": wid,
                "outcome": outcome,
                "status": "pending_human_review",
                "manual_review_required": True,
                "automatic_reoffer": False,
                "review_reason": ("decision_unconfirmable" if outcome == "unconfirmable"
                                  else "work_item_unknown"),
                "result_peer_id": peer.peer_id,
                "result_event_id": event.event_id,
                "result_is_authorization": False,
                "fenced": False,
            }
            try:
                self.stream.append(WORK_REVIEW_REQUIRED_KIND, review_payload)
            except Exception:
                return "error"
            review_mem.add(key)
        if key in mem:
            return "duplicate"
        seen_payload: dict[str, Any] = {
            "body_id": self.body_id,
            "work_id": wid,
            "outcome": outcome,
            "result_peer_id": peer.peer_id,  # the body whose stream holds the result
            "result_event_id": event.event_id,
            "result_is_authorization": False,
            "fenced": False,
        }
        if "deny_reason" in payload:
            seen_payload["deny_reason"] = payload.get("deny_reason")
        if payload.get("recovered") is True:
            seen_payload["recovered"] = True  # slice 35: the result was recovered
        if "server_gear_claim" in payload or "server_gear" in payload:
            # a gear in a result is only a claim; it authorizes nobody
            seen_payload["result_gear_claim"] = payload.get(
                "server_gear_claim", payload.get("server_gear"))
            seen_payload["gear_is_claim"] = True
        try:
            self.stream.append(WORK_RESULT_SEEN_KIND, seen_payload)
        except Exception:
            return "error"
        mem.add(key)
        return "seen"

    def _requeue_intake_backlog(self) -> list[str]:
        """Re-queue intaken work that is neither queued nor pulled (local only)."""
        ctx = getattr(self, "_intake_ctx", None)
        if ctx is None:
            return []
        out: list[str] = []
        for wid, payload in ctx["intaken"].items():
            if wid in ctx["handled"] or wid in ctx["queued"]:
                continue
            try:
                self.enqueue(self._upstream_item(wid, payload))
            except Exception:
                continue
            ctx["queued"].add(wid)
            out.append(wid)
        return out

    # --- audit cross-check binding (slice 24) --------------------------

    def bind_audit(self, audit_decider: Any, side_current: Any = None) -> None:
        """Bind this local body to the server audit chain's cross-check.

        audit_decider: an AuditedGearDecider over the A-format segmented audit chain.
        side_current: optional SideCurrent over the same audit chain; the loop steps it
        once per tick *after* this tick's decision. Binding grants no gear by itself:
        the gear still comes from decide_from_chain's cross-check (chain-derived gear ==
        top-level current_gear, no known prefix divergence).
        """
        self.audit_decider = audit_decider
        self.loop.audit_decider = audit_decider
        self.side_current = side_current
        self.loop.side_current = side_current
        # slice 26: a local body writes the audit chain only through a body-role appender.
        self.audit_writer_role = getattr(self.audit_decider.appender, "writer_role", None) \
            if self.audit_decider is not None else None
        self._use_body_role_audit()

    # --- slice 26: body-role audit appends -----------------------------

    def _audit_chain_modules(self):
        import sys
        ac = str(Path(__file__).resolve().parent.parent / "audit_chain")
        if ac not in sys.path:
            sys.path.insert(0, ac)
        import incremental_append  # noqa: E402
        import audited_decision  # noqa: E402
        return incremental_append, audited_decision

    def _restrict_side_current_writer(self) -> None:
        """Slice 26: the side-current reachable from this body gets a side_current-role
        appender (PREFIX_DIVERGENCE only), so it cannot be used to append GEAR_SWITCH."""
        side = self.side_current
        app = getattr(side, "appender", None)
        if side is None or app is None:
            return
        if getattr(app, "writer_role", None) == "side_current":
            return
        ia, _ = self._audit_chain_modules()
        side.appender = ia.role_view(app, "side_current")

    def _use_body_role_audit(self) -> None:
        """Replace this body's audit decider by one over a body-role appender on the
        same audit files. The side-current gets its own side_current-role appender (it
        records PREFIX_DIVERGENCE, which the body role may not append)."""
        self._restrict_side_current_writer()
        if self.audit_decider is None:
            return
        if getattr(self.audit_decider.appender, "writer_role", None) == "body":
            self.audit_writer_role = "body"
            return
        ia, ad = self._audit_chain_modules()
        src = self.audit_decider.appender
        body_app = ia.body_view(src)
        dec = ad.AuditedGearDecider(
            body_app,
            gear_source_label=getattr(self.audit_decider, "gear_source_label", "api"),
            segmented=getattr(self.audit_decider, "segmented", None),
            side_path=getattr(self.audit_decider, "side_path", None),
        )
        self.audit_decider = dec
        self.loop.audit_decider = dec
        self.audit_writer_role = "body"

    def _record_authority_claim(self, attempt: str, detail: dict[str, Any]) -> Event:
        payload = {
            "body_id": self.body_id,
            "claim_only": True,
            "refused": True,
            "attempt": attempt,
            "reason": "writer_role_body_cannot_write_authority",
            "fenced": False,
        }
        payload.update(detail)
        ev = self.stream.append(AUDIT_AUTHORITY_CLAIM_KIND, payload)
        self.state.catch_up(self.stream)
        return ev

    def append_audit_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Try to append one event to the bound audit chain as this body's writer.

        The body's audit appender has writer_role=body: only AUTH_DECISION, WORK_DONE,
        POLL_OK. GEAR_SWITCH (or anything else) is refused before writing; the attempt is
        recorded as a claim in this body's own stream. Never fences; never raises for a
        role refusal. Not bound to an audit chain -> refused too (claim recorded).
        """
        event = dict(event or {})
        etype = event.get("event_type")
        if self.audit_decider is None:
            self._record_authority_claim("append_audit_event", {
                "attempted_event_type": etype, "append_error": "no_audit_binding"})
            return {"appended": False, "refused": True, "reason": "no_audit_binding",
                    "fenced": False, "claim_recorded": True}
        self._use_body_role_audit()
        ia, _ = self._audit_chain_modules()
        try:
            res = self.audit_decider.appender.append(event, memory_gear_source="api")
        except ia.WriterRoleError as exc:
            self._record_authority_claim("append_audit_event", {
                "attempted_event_type": etype,
                "attempted_new_gear": event.get("new_gear"),
                "append_error": f"WriterRoleError: {exc}"})
            return {"appended": False, "refused": True,
                    "reason": "writer_role_body_cannot_write_authority",
                    "fenced": False, "claim_recorded": True}
        except Exception as exc:
            return {"appended": False, "refused": True,
                    "reason": f"audit_append_failed:{type(exc).__name__}",
                    "fenced": False, "claim_recorded": False}
        return {"appended": True, "refused": False, "event_id": res.event.get("event_id"),
                "event_type": res.event.get("event_type"), "fenced": False}

    def set_audit_top_level_gear(self, gear: Any) -> dict[str, Any]:
        """Try to change A's top-level current_gear. Body role -> refused, claim recorded
        in this body's own stream, top-level value unchanged. Never fences."""
        if self.audit_decider is None:
            self._record_authority_claim("set_top_level_current_gear", {
                "attempted_current_gear": gear, "append_error": "no_audit_binding"})
            return {"changed": False, "refused": True, "reason": "no_audit_binding",
                    "fenced": False, "claim_recorded": True}
        self._use_body_role_audit()
        ia, _ = self._audit_chain_modules()
        try:
            out = self.audit_decider.appender.set_top_level_current_gear(gear)
        except ia.WriterRoleError as exc:
            self._record_authority_claim("set_top_level_current_gear", {
                "attempted_current_gear": gear,
                "append_error": f"WriterRoleError: {exc}"})
            return {"changed": False, "refused": True,
                    "reason": "writer_role_body_cannot_write_authority",
                    "fenced": False, "claim_recorded": True}
        except Exception as exc:
            return {"changed": False, "refused": True,
                    "reason": f"top_level_write_failed:{type(exc).__name__}",
                    "fenced": False, "claim_recorded": False}
        return {"changed": True, "refused": False, "fenced": False, **out}

    # --- tick ---------------------------------------------------------

    def tick(self) -> dict[str, Any]:
        """One body step under the shared tick lock: peers first, then own loop.

        Peer exchange and own upstream/auth share one critical section, so another
        LocalBody cannot interleave an offer between pull_peers and loop.tick.
        """
        with self.loop._tick_lock:
            peer_results = self.pull_peers()
            own = self.loop.tick()
            out = dict(own)
            out["body_id"] = self.body_id
            out["peers"] = peer_results
            out["fenced"] = False  # hard: multi-body never introduces a fence
            return out

    def run(self, ticks: int = 1) -> list[dict[str, Any]]:
        return [self.tick() for _ in range(int(ticks))]

    def enqueue(self, item: dict[str, Any]) -> None:
        """Append one work item to this body's local upstream spool."""
        line = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
        with open(self.spool_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def set_own_gear(self, server_gear: int, *, source: str = "local") -> Event:
        """Append gear.set into *this* body's stream only, as a recorded *claim*.

        Slice 24: not authoritative. It does not change the server gear used for
        authorization (only the audit-chain cross-checked server gear does).
        """
        ev = self.stream.append(
            "gear.set",
            {"server_gear": int(server_gear), "source": source, "body_id": self.body_id,
             "claim_only": True},
        )
        self.state.catch_up(self.stream)
        return ev


@dataclass
class LocalColony:
    """Several local bodies under one root; no shared centre, no quorum."""

    root: Path
    bodies: dict[str, LocalBody]

    @classmethod
    def create(
        cls,
        root: Path | str,
        body_ids: tuple[str, ...] = ("body-a", "body-b", "body-c"),
    ) -> "LocalColony":
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        # Wire each body to every other body's stream root.
        stream_roots = {bid: root / bid / "stream" for bid in body_ids}
        bodies: dict[str, LocalBody] = {}
        for bid in body_ids:
            peers = [
                PeerRef(peer_id=other, stream_root=stream_roots[other])
                for other in body_ids
                if other != bid
            ]
            bodies[bid] = LocalBody(root=root / bid, body_id=bid, peers=peers)
        # Ensure every body's stream exists so peers can read empty tails
        # (absent tests deliberately remove a peer stream afterwards).
        for body in bodies.values():
            # slice 31: birth is the owner's own act. EventStream construction no
            # longer creates storage, so each new body establishes its own store here.
            body.stream.create_store()
        return cls(root=root, bodies=bodies)

    def tick_all(self) -> dict[str, dict[str, Any]]:
        return {bid: body.tick() for bid, body in self.bodies.items()}

    def body(self, body_id: str) -> LocalBody:
        return self.bodies[body_id]
