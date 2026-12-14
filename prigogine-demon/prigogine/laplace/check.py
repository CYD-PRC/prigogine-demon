"""Recompute a closed-world claim and compare its proof bytes."""
from __future__ import annotations

from .engine import answer
from .model import ClosedWorld, LaplaceClaim


__all__ = ("check",)


def _unverified_claim() -> LaplaceClaim:
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=None,
        facts_hash=None,
        rules_hash=None,
        proof=b"",
    )


def check(world: ClosedWorld, proof: bytes) -> LaplaceClaim:
    """Return the recomputed claim only when supplied bytes match exactly."""
    if type(proof) is not bytes:
        return _unverified_claim()
    recomputed = answer(world)
    if recomputed.world_id is None or recomputed.facts_hash is None or recomputed.rules_hash is None:
        return recomputed
    if proof == recomputed.proof:
        return recomputed
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=recomputed.world_id,
        facts_hash=recomputed.facts_hash,
        rules_hash=recomputed.rules_hash,
        proof=b"",
    )
