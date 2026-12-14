"""Deterministic ordered resolution over one verified finite snapshot."""
from __future__ import annotations

import hashlib
import json

from .model import Clause, ClosedWorld, LaplaceClaim, Literal


_HEX_DIGITS = "0123456789abcdef"


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _literal_object(value: Literal):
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


def _is_tautology(clause):
    for left in clause:
        for right in clause:
            if left["atom"] == right["atom"] and left["neg"] != right["neg"]:
                return True
    return False


def _valid_literal(value):
    return (
        type(value) is Literal
        and type(value.atom) is str
        and value.atom != ""
        and type(value.neg) is bool
    )


def _valid_hash(value):
    return (
        type(value) is str
        and len(value) == 64
        and all(character in _HEX_DIGITS for character in value)
    )


def _valid_budget(value):
    return type(value) is int and value >= 0


def _canonical_world(world):
    if type(world) is not ClosedWorld:
        return None
    if type(world.world_id) is not str or world.world_id == "":
        return None
    if not _valid_hash(world.facts_hash) or not _valid_hash(world.rules_hash):
        return None
    if not all(_valid_budget(value) for value in (world.max_steps, world.max_nodes, world.max_memory)):
        return None
    if type(world.facts) is not tuple or not all(_valid_literal(value) for value in world.facts):
        return None
    if type(world.rules) is not tuple:
        return None
    for clause in world.rules:
        if type(clause) is not Clause or type(clause.literals) is not tuple:
            return None
        if not all(_valid_literal(value) for value in clause.literals):
            return None
    if not _valid_literal(world.q):
        return None

    facts = _canonical_literals(world.facts)
    rules = []
    for clause in world.rules:
        canonical = _canonical_literals(clause.literals)
        encoded = _canonical_json(canonical)
        if all(_canonical_json(existing) != encoded for existing in rules):
            rules.append(canonical)
    rules.sort(key=_canonical_json)
    facts_hash = hashlib.sha256(_canonical_json(facts).encode("utf-8")).hexdigest()
    rules_hash = hashlib.sha256(_canonical_json(rules).encode("utf-8")).hexdigest()
    if facts_hash != world.facts_hash or rules_hash != world.rules_hash:
        return None
    return facts, rules


def _invalid_claim():
    return LaplaceClaim(
        status="unknown",
        claim_only=True,
        world_id=None,
        facts_hash=None,
        rules_hash=None,
        proof=b"",
    )


def _negated_literal(value):
    return {"atom": value["atom"], "neg": not value["neg"]}


def _claim(world, status, theory, trace, stopped):
    q = _literal_object(world.q)
    proof = {
        "assumption_entail": [_negated_literal(q)],
        "assumption_refute": [q],
        "claim_only": True,
        "facts_hash": world.facts_hash,
        "q": q,
        "rules_hash": world.rules_hash,
        "status": status,
        "stopped": stopped,
        "theory_clauses": theory,
        "trace": trace,
        "world_id": world.world_id,
    }
    return LaplaceClaim(
        status=status,
        claim_only=True,
        world_id=world.world_id,
        facts_hash=world.facts_hash,
        rules_hash=world.rules_hash,
        proof=_canonical_json(proof).encode("utf-8"),
    )


def _resolution_step(resolvent, atom, phase, left_index, right_index, added, tautology, duplicate):
    return {
        "added": added,
        "atom": atom,
        "duplicate": duplicate,
        "kind": "resolve",
        "left": left_index,
        "phase": phase,
        "resolvent": resolvent,
        "right": right_index,
        "tautology": tautology,
    }


def _resolve_phase(theory, assumption, phase, world, counts, trace):
    table = [list(clause) for clause in theory]
    if assumption is not None:
        table.append(assumption)
    if len(table) > world.max_nodes:
        return False, True

    given = 0
    while given < len(table):
        previous = 0
        while previous < given:
            left_clause = table[previous]
            right_clause = table[given]
            atoms = []
            for left in left_clause:
                for right in right_clause:
                    if left["atom"] == right["atom"] and left["neg"] != right["neg"]:
                        if left["atom"] not in atoms:
                            atoms.append(left["atom"])
            atoms.sort()
            for atom in atoms:
                if counts["steps"] >= world.max_steps or counts["memory"] >= world.max_memory:
                    return False, True
                counts["steps"] += 1
                counts["memory"] += 1
                resolvent = _normalize_objects([
                    item for item in left_clause + right_clause if item["atom"] != atom
                ])
                tautology = _is_tautology(resolvent)
                duplicate = not tautology and resolvent in table
                added = not tautology and not duplicate
                over_nodes = added and len(table) + 1 > world.max_nodes
                trace.append(_resolution_step(
                    resolvent,
                    atom,
                    phase,
                    previous,
                    given,
                    added and not over_nodes,
                    tautology,
                    duplicate,
                ))
                if over_nodes:
                    return False, True
                if added:
                    table.append(resolvent)
                    if resolvent == []:
                        return True, False
            previous += 1
        given += 1
    return False, False


def _input_contradiction_atom(facts):
    atoms = []
    for left in facts:
        for right in facts:
            if left["atom"] == right["atom"] and left["neg"] != right["neg"]:
                if left["atom"] not in atoms:
                    atoms.append(left["atom"])
    if not atoms:
        return None
    atoms.sort()
    return atoms[0]


def answer(world: ClosedWorld) -> LaplaceClaim:
    """Answer only whether the verified finite clauses bear on q."""
    canonical = _canonical_world(world)
    if canonical is None:
        return _invalid_claim()
    facts, rules = canonical
    theory = [[literal] for literal in facts]
    theory.extend(clause for clause in rules if not _is_tautology(clause))

    contradiction_atom = _input_contradiction_atom(facts)
    if contradiction_atom is not None:
        trace = [{"atom": contradiction_atom, "kind": "input_contradiction"}]
        return _claim(world, "unknown", theory, trace, None)
    if any(clause == [] for clause in theory):
        trace = [{"atom": None, "kind": "input_contradiction"}]
        return _claim(world, "unknown", theory, trace, None)

    counts = {"steps": 0, "memory": 0}
    trace = []
    empty, budget = _resolve_phase(theory, None, "theory", world, counts, trace)
    if budget:
        return _claim(world, "unconfirmable", theory, trace, "budget")
    if empty:
        return _claim(world, "unknown", theory, trace, None)

    q = _literal_object(world.q)
    empty, budget = _resolve_phase(theory, [_negated_literal(q)], "entail", world, counts, trace)
    if budget:
        return _claim(world, "unconfirmable", theory, trace, "budget")
    if empty:
        return _claim(world, "entailed", theory, trace, None)

    empty, budget = _resolve_phase(theory, [q], "refute", world, counts, trace)
    if budget:
        return _claim(world, "unconfirmable", theory, trace, "budget")
    if empty:
        return _claim(world, "refuted", theory, trace, None)
    return _claim(world, "unknown", theory, trace, None)
