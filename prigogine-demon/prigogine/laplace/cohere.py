"""Check coherence between a presented world, closedness and claim."""
from __future__ import annotations

from .closedness import closedness_proof
from .engine import answer
from .model import ClosedWorld, LaplaceClaim
from .recheck import recheck


__all__ = ("cohere",)


def _unverified_claim() -> LaplaceClaim:
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=None,
        facts_hash=None,
        rules_hash=None,
        proof=b"",
    )


def cohere(
    world: ClosedWorld,
    closedness: bytes,
    claim: LaplaceClaim,
) -> LaplaceClaim:
    """Return a rechecked claim only when attached closedness matches."""
    if type(world) is not ClosedWorld or type(closedness) is not bytes or type(claim) is not LaplaceClaim:
        return _unverified_claim()
    seen = answer(world)
    if seen.world_id is None or seen.facts_hash is None or seen.rules_hash is None:
        return seen
    expected = closedness_proof(
        world.world_id,
        world.facts,
        world.rules,
        world.q,
        world.max_steps,
        world.max_nodes,
        world.max_memory,
    )
    if closedness != expected:
        return LaplaceClaim(
            status="unknown",
            claim_only=True,
            world_id=seen.world_id,
            facts_hash=seen.facts_hash,
            rules_hash=seen.rules_hash,
            proof=b"",
        )
    return recheck(world, claim)
