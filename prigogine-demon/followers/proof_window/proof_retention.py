"""Retention window for commit_proofs in the streaming follower state.

Prototype only; not deployed. Does not change _apply or its SQL.

Rule: keep a proof for index k only if  k > applied_index - W.
Everything newer than that is kept, which includes:
  - the crash-replay range (persisted applied_index .. actually applied),
  - entries committed but not yet applied,
  - the uncommitted tail (index > commit_index).

W must be larger than the maximum replay distance. With a save cadence of N
applied entries, the in-memory applied_index is at most N ahead of the
persisted one, and one more entry may have been applied to the DB before the
applied_index update when the process dies, so replay distance <= N + 1.
Default W = N + margin = 500 + 500 = 1000.
"""
from __future__ import annotations

from typing import Any, Callable

RETENTION_KEY = "proof_retention"


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def trim_commit_proofs(state: dict, window: int) -> dict:
    """Drop proofs with index <= applied_index - window. Mutates state.

    Non-numeric keys are kept (cannot prove they are old).
    """
    window = int(window)
    if window < 0:
        raise ValueError("window must be >= 0")
    proofs = state.get("commit_proofs")
    if not isinstance(proofs, dict):
        return {"removed": 0, "kept": 0, "floor": None}
    applied = int(state.get("applied_index") or 0)
    floor = applied - window  # keep k > floor
    removed = 0
    for key in list(proofs.keys()):
        k = _int_or_none(key)
        if k is None:
            continue
        if k <= floor:
            del proofs[key]
            removed += 1
    info = state.setdefault(RETENTION_KEY, {})
    info["window"] = window
    info["floor"] = floor
    info["kept"] = len(proofs)
    info["removed_total"] = int(info.get("removed_total") or 0) + removed
    return {"removed": removed, "kept": len(proofs), "floor": floor}


def retained_save(save_state: Callable[[dict], None], window: int) -> Callable[[dict], None]:
    """Wrap a state saver so proofs are trimmed right before each save.

    Because the follower merges leader proofs into state before saving, doing
    the trim inside the saver also removes proofs the leader re-sent.
    """

    def _save(state: dict) -> None:
        trim_commit_proofs(state, window)
        save_state(state)

    return _save
