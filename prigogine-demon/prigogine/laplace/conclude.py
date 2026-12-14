"""Compose declaration, answering and proof verification for one snapshot."""
from __future__ import annotations

from .check import check
from .declare import declare
from .engine import answer
from .model import Clause, ClosedWorld, LaplaceClaim, Literal


__all__ = ("conclude",)


def conclude(
    world_id: str,
    facts: tuple[Literal, ...],
    rules: tuple[Clause, ...],
    q: Literal,
    max_steps: int,
    max_nodes: int,
    max_memory: int,
) -> tuple[ClosedWorld, LaplaceClaim] | None:
    """Return one declared world and its verified claim, or None."""
    world = declare(world_id, facts, rules, q, max_steps, max_nodes, max_memory)
    if world is None:
        return None
    claim = answer(world)
    checked = check(world, claim.proof)
    return world, checked
