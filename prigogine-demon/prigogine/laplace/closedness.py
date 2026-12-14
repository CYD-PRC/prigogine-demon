"""Canonical closedness bytes and their recomputation-based attestation."""
from __future__ import annotations

import json

from .declare import declare
from .model import Clause, LaplaceClaim, Literal
from .recheck import recheck


__all__ = ("attest", "closedness_proof")


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _closedness_from_world(world):
    value = {
        "world_id": world.world_id,
        "facts_hash": world.facts_hash,
        "rules_hash": world.rules_hash,
        "q": {"atom": world.q.atom, "neg": world.q.neg},
        "max_steps": world.max_steps,
        "max_nodes": world.max_nodes,
        "max_memory": world.max_memory,
    }
    return _canonical_json(value).encode("utf-8")


def _unverified_claim() -> LaplaceClaim:
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=None,
        facts_hash=None,
        rules_hash=None,
        proof=b"",
    )


def closedness_proof(
    world_id: str,
    facts: tuple[Literal, ...],
    rules: tuple[Clause, ...],
    q: Literal,
    max_steps: int,
    max_nodes: int,
    max_memory: int,
) -> bytes | None:
    """Return canonical closedness bytes, or None for malformed content."""
    declared = declare(world_id, facts, rules, q, max_steps, max_nodes, max_memory)
    if declared is None:
        return None
    return _closedness_from_world(declared)


def attest(
    world_id: str,
    facts: tuple[Literal, ...],
    rules: tuple[Clause, ...],
    q: Literal,
    max_steps: int,
    max_nodes: int,
    max_memory: int,
    closedness: bytes,
    claim: LaplaceClaim,
) -> LaplaceClaim | None:
    """Return a rechecked claim only when closedness bytes match exactly."""
    declared = declare(world_id, facts, rules, q, max_steps, max_nodes, max_memory)
    if declared is None:
        return None
    if type(closedness) is not bytes or type(claim) is not LaplaceClaim:
        return _unverified_claim()
    expected = _closedness_from_world(declared)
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
