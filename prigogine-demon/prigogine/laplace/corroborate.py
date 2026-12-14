"""Corroborate a presented world and its separate closedness bytes."""
from __future__ import annotations

from .closedness import closedness_proof
from .declare import declare
from .engine import answer
from .model import Clause, ClosedWorld, LaplaceClaim, Literal
from .recheck import recheck


__all__ = ("corroborate",)


def _unverified_claim() -> LaplaceClaim:
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=None,
        facts_hash=None,
        rules_hash=None,
        proof=b"",
    )


def _same_declaration(world, declared):
    return (
        world.world_id == declared.world_id
        and world.q == declared.q
        and world.max_steps == declared.max_steps
        and world.max_nodes == declared.max_nodes
        and world.max_memory == declared.max_memory
        and world.facts_hash == declared.facts_hash
        and world.rules_hash == declared.rules_hash
    )


def corroborate(
    world_id: str,
    facts: tuple[Literal, ...],
    rules: tuple[Clause, ...],
    q: Literal,
    max_steps: int,
    max_nodes: int,
    max_memory: int,
    world: ClosedWorld,
    closedness: bytes,
    claim: LaplaceClaim,
) -> LaplaceClaim | None:
    """Return a rechecked claim only when world and closedness both match."""
    declared = declare(world_id, facts, rules, q, max_steps, max_nodes, max_memory)
    if declared is None:
        return None
    if type(world) is not ClosedWorld or type(closedness) is not bytes or type(claim) is not LaplaceClaim:
        return _unverified_claim()
    seen = answer(world)
    if seen.world_id is None or seen.facts_hash is None or seen.rules_hash is None:
        return seen
    if not _same_declaration(world, declared):
        return LaplaceClaim(
            status="unknown",
            claim_only=True,
            world_id=seen.world_id,
            facts_hash=seen.facts_hash,
            rules_hash=seen.rules_hash,
            proof=b"",
        )
    expected = closedness_proof(world_id, facts, rules, q, max_steps, max_nodes, max_memory)
    if closedness != expected:
        return LaplaceClaim(
            status="unknown",
            claim_only=True,
            world_id=declared.world_id,
            facts_hash=declared.facts_hash,
            rules_hash=declared.rules_hash,
            proof=b"",
        )
    return recheck(declared, claim)
