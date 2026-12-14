"""Declare caller-selected finite content with canonical content hashes."""
from __future__ import annotations

import hashlib
import json

from .model import Clause, ClosedWorld, Literal


__all__ = ("declare",)


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _literal_object(value):
    return {"atom": value.atom, "neg": value.neg}


def _normalize_objects(items):
    ordered = sorted(items, key=lambda item: (item["atom"], item["neg"]))
    unique = []
    for item in ordered:
        if not unique or item != unique[-1]:
            unique.append(item)
    return unique


def _canonical_literals(values):
    return _normalize_objects([_literal_object(value) for value in values])


def _valid_literal(value):
    return (
        type(value) is Literal
        and type(value.atom) is str
        and value.atom != ""
        and type(value.neg) is bool
    )


def _valid_budget(value):
    return type(value) is int and value >= 0


def _valid_content(world_id, facts, rules, q, budgets):
    if type(world_id) is not str or world_id == "":
        return False
    if type(facts) is not tuple or not all(_valid_literal(value) for value in facts):
        return False
    if type(rules) is not tuple:
        return False
    for clause in rules:
        if type(clause) is not Clause or type(clause.literals) is not tuple:
            return False
        if not all(_valid_literal(value) for value in clause.literals):
            return False
    if not _valid_literal(q):
        return False
    return all(_valid_budget(value) for value in budgets)


def declare(
    world_id: str,
    facts: tuple[Literal, ...],
    rules: tuple[Clause, ...],
    q: Literal,
    max_steps: int,
    max_nodes: int,
    max_memory: int,
) -> ClosedWorld | None:
    """Return a new declared world, or None for malformed content."""
    if not _valid_content(world_id, facts, rules, q, (max_steps, max_nodes, max_memory)):
        return None

    canonical_facts = _canonical_literals(facts)
    canonical_rules = []
    for clause in rules:
        canonical = _canonical_literals(clause.literals)
        encoded = _canonical_json(canonical)
        if all(_canonical_json(existing) != encoded for existing in canonical_rules):
            canonical_rules.append(canonical)
    canonical_rules.sort(key=_canonical_json)
    facts_hash = hashlib.sha256(_canonical_json(canonical_facts).encode("utf-8")).hexdigest()
    rules_hash = hashlib.sha256(_canonical_json(canonical_rules).encode("utf-8")).hexdigest()
    return ClosedWorld(
        world_id=world_id,
        facts=facts,
        rules=rules,
        facts_hash=facts_hash,
        rules_hash=rules_hash,
        q=q,
        max_steps=max_steps,
        max_nodes=max_nodes,
        max_memory=max_memory,
    )
