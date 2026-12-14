"""Closed-world claims with deterministic snapshot-bound proofs."""
from .engine import answer
from .model import Clause, ClosedWorld, LaplaceClaim, Literal


__all__ = ("Clause", "ClosedWorld", "LaplaceClaim", "Literal", "answer")
