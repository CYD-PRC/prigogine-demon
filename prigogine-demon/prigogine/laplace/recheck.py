"""Recheck a supplied world and claim as one recomputed pair."""
from __future__ import annotations

from .check import check
from .model import ClosedWorld, LaplaceClaim


__all__ = ("recheck",)


def _unverified_claim() -> LaplaceClaim:
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=None,
        facts_hash=None,
        rules_hash=None,
        proof=b"",
    )


def recheck(world: ClosedWorld, claim: LaplaceClaim) -> LaplaceClaim:
    """Return the checked claim only when the entire supplied pair matches."""
    if type(world) is not ClosedWorld or type(claim) is not LaplaceClaim:
        return _unverified_claim()
    checked = check(world, claim.proof)
    if checked.world_id is None or checked.facts_hash is None or checked.rules_hash is None:
        return checked
    if claim == checked:
        return checked
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=checked.world_id,
        facts_hash=checked.facts_hash,
        rules_hash=checked.rules_hash,
        proof=b"",
    )
