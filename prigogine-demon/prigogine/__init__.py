"""Prigogine demon body kernel — parallel prototype (not production).

Slice 1: append-only segmented event stream, incremental derived state with
checkpoint resume, fail-closed gear decision, body loop that treats upstream
absence as a normal fluctuation.

Slice 23: multiple local bodies exchanging only append-only peer tails;
peer absence is a local fluctuation; peers never authorize each other.

Slice 24: a local body's own stream is not an authority either. Its gear.set is a
recorded claim; local-body authorization uses only the audit-chain cross-checked
server gear, otherwise unknown -> deny. Denial is not a fence.

Slice 25: the same rule holds for every BodyLoop, including the slice-1 single loop.
No prototype event-stream gear.set (whatever its source) is an authority; without an
audit cross-check the server gear is unknown and every authorization denies.

Slice 26: a bound local body writes the audit chain only through a body-role appender
(AUTH_DECISION / WORK_DONE / POLL_OK). Its attempts to append GEAR_SWITCH or change
top-level current_gear are refused and recorded as audit.authority_claim in its own
stream. Refusal is not a fence.

Slice 27: work flows between local bodies. A body appends work.offer (work id) to its
own stream; a peer reading that tail appends work.intake to its own stream and queues
the work in its own local upstream, at most once per work id (memory = own stream's
work.intake records, not the discardable peer cursor, no central ledger). Intaken work
is authorized only by the receiving body's cross-checked server gear; an offer's gear is
a claim. A missing peer loses nothing: the offer stays in the sender's stream.

Slice 34: peer_work_intake is decided at most once. The receiving body peeks its local
spool, appends work.pulled to its own stream first, and only then drops the spool line.
A failed work.pulled leaves the spool and skips the decision (fluctuation). A spool line
whose work_id already has work.pulled is dropped without a second decision. No central
ledger, no fence.

Slice 33: the result flows back. After the receiving body decides on peer-intaken work
(done or denied) it appends work.result to its own stream; the sending body, reading
that tail, appends work.result.seen to its own stream once per result event (memory =
own stream). A result is not an authorization; work.result.seen is not re-observed.
"""

__version__ = "0.1.0"

from .gears import (
    GEAR_NAMES,
    GearDecision,
    decide_authorization,
)
from .event_stream import EventStream, Event
from .derived_state import DerivedState, Checkpoint
from .body_loop import BodyLoop, Upstream, FileUpstream
from .absence_edges import (
    AbsenceEdgeMemory,
    UPSTREAM_ABSENT_KIND,
    UPSTREAM_PRESENT_KIND,
    PEER_PRESENT_KIND,
)
from .local_bodies import (
    LocalBody,
    LocalColony,
    PeerRef,
    PeerAbsent,
    PEER_ABSENT_KIND,
    PEER_OBSERVED_KIND,
    iter_peer_events,
    WORK_OFFER_KIND,
    WORK_INTAKE_KIND,
    WORK_PULLED_KIND,
    ECHO_KINDS,
    WORK_RESULT_KIND,
    WORK_RESULT_SEEN_KIND,
    WORK_REVIEW_REQUIRED_KIND,
    WORK_REVIEW_RESOLVED_KIND,
)

__all__ = [
    "GEAR_NAMES",
    "GearDecision",
    "decide_authorization",
    "EventStream",
    "Event",
    "DerivedState",
    "Checkpoint",
    "BodyLoop",
    "Upstream",
    "FileUpstream",
    "LocalBody",
    "LocalColony",
    "PeerRef",
    "PeerAbsent",
    "PEER_ABSENT_KIND",
    "PEER_OBSERVED_KIND",
    "iter_peer_events",
    "WORK_OFFER_KIND",
    "WORK_INTAKE_KIND",
    "WORK_PULLED_KIND",
    "ECHO_KINDS",
    "WORK_RESULT_KIND",
    "WORK_RESULT_SEEN_KIND",
    "WORK_REVIEW_REQUIRED_KIND",
    "WORK_REVIEW_RESOLVED_KIND",
    "AbsenceEdgeMemory",
    "UPSTREAM_ABSENT_KIND",
    "UPSTREAM_PRESENT_KIND",
    "PEER_PRESENT_KIND",
]
