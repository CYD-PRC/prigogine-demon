"""Immutable input and claim types for a declared finite world."""
from __future__ import annotations

from dataclasses import dataclass


_STATUSES = ("entailed", "refuted", "unknown", "unconfirmable")


@dataclass(frozen=True)
class Literal:
    atom: str
    neg: bool


@dataclass(frozen=True)
class Clause:
    literals: tuple[Literal, ...]


@dataclass(frozen=True)
class ClosedWorld:
    world_id: str
    facts: tuple[Literal, ...]
    rules: tuple[Clause, ...]
    facts_hash: str
    rules_hash: str
    q: Literal
    max_steps: int
    max_nodes: int
    max_memory: int


@dataclass(frozen=True)
class LaplaceClaim:
    status: str
    claim_only: bool
    world_id: str | None
    facts_hash: str | None
    rules_hash: str | None
    proof: bytes

    def __post_init__(self) -> None:
        if self.claim_only is not True:
            raise ValueError("claim_only must be True")
        if self.status not in _STATUSES:
            raise ValueError("invalid claim status")
