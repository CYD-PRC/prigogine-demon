"""L1: deterministic, non-authoritative claims over verified closed worlds."""
from __future__ import annotations

import ast
import builtins
import dataclasses
import hashlib
import json
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import Clause, ClosedWorld, LaplaceClaim, Literal, answer


P = Literal("p", False)
NOT_P = Literal("p", True)
R = Literal("r", False)
S = Literal("s", False)
KEY_RULE = Clause((NOT_P, R))


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def literal_object(value):
    return {"atom": value.atom, "neg": value.neg}


def canonical_literals(values):
    result = []
    for item in sorted((literal_object(value) for value in values), key=lambda item: (item["atom"], item["neg"])):
        if item not in result:
            result.append(item)
    return result


def content_hashes(facts, rules):
    canonical_facts = canonical_literals(facts)
    canonical_rules = []
    encoded_rules = sorted(canonical_json(canonical_literals(clause.literals)) for clause in rules)
    for encoded in encoded_rules:
        if encoded not in [canonical_json(existing) for existing in canonical_rules]:
            canonical_rules.append(json.loads(encoded))
    return (
        hashlib.sha256(canonical_json(canonical_facts).encode("utf-8")).hexdigest(),
        hashlib.sha256(canonical_json(canonical_rules).encode("utf-8")).hexdigest(),
    )


def make_world(*, facts=(P,), rules=(KEY_RULE,), q=R, world_id="w", max_steps=32, max_nodes=32, max_memory=32):
    facts_hash, rules_hash = content_hashes(facts, rules)
    return ClosedWorld(
        world_id=world_id,
        facts=tuple(facts),
        rules=tuple(rules),
        facts_hash=facts_hash,
        rules_hash=rules_hash,
        q=q,
        max_steps=max_steps,
        max_nodes=max_nodes,
        max_memory=max_memory,
    )


def proof_of(claim):
    return json.loads(claim.proof.decode("utf-8"))


def constant_assignment(node):
    if isinstance(node, ast.Constant):
        return node.value is None or type(node.value) in (str, int, bool)
    if isinstance(node, ast.Tuple):
        return all(constant_assignment(item) for item in node.elts)
    return False


class LaplaceL1Tests(unittest.TestCase):
    def test_two_calls_identical_proof_bytes(self):
        world = make_world()
        first = answer(world)
        second = answer(world)
        self.assertEqual(first.status, "entailed")
        self.assertTrue(first.claim_only)
        self.assertEqual(first, second)
        self.assertEqual(first.proof, second.proof)
        self.assertEqual(proof_of(first)["facts_hash"], world.facts_hash)

    def test_adding_a_fact_does_not_turn_entailed_into_refuted(self):
        self.assertEqual(answer(make_world()).status, "entailed")
        self.assertEqual(answer(make_world(facts=(P, S))).status, "entailed")
        contradictory = answer(make_world(facts=(P, NOT_P)))
        self.assertEqual(contradictory.status, "unknown")
        self.assertNotEqual(contradictory.status, "refuted")

    def test_missing_fact_is_unknown_not_refuted(self):
        claim = answer(make_world(q=S))
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.status, "refuted")

    def test_missing_hash_is_unknown(self):
        world = make_world()
        changed = ("0" if world.facts_hash[0] != "0" else "1") + world.facts_hash[1:]
        for value in ("", changed):
            with self.subTest(value=value):
                claim = dataclasses.replace(world, facts_hash=value)
                result = answer(claim)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_complementary_facts_are_unknown(self):
        world = make_world(facts=(P, NOT_P), max_steps=0)
        claim = answer(world)
        proof = proof_of(claim)
        self.assertEqual(claim.status, "unknown")
        self.assertEqual(proof["facts_hash"], world.facts_hash)
        self.assertEqual(proof["trace"], [{"atom": "p", "kind": "input_contradiction"}])
        self.assertIsNone(proof["stopped"])

    def test_derived_contradiction_is_unknown(self):
        rules = (Clause((NOT_P,)),)
        self.assertEqual(answer(make_world(rules=rules, q=R)).status, "unknown")
        contradicted_q = answer(make_world(rules=rules, q=P))
        self.assertEqual(contradicted_q.status, "unknown")
        self.assertNotEqual(contradicted_q.status, "entailed")

    def test_budget_exhaustion_is_unconfirmable_without_side_effects(self):
        world = make_world(max_steps=0)
        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")), \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")), \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")):
            claim = answer(world)
        self.assertEqual(claim.status, "unconfirmable")
        self.assertEqual(proof_of(claim)["stopped"], "budget")

    def test_import_scan_and_no_module_state(self):
        package = Path(__import__("prigogine.laplace", fromlist=["answer"]).__file__).parent
        allowed_modules = {"hashlib", "json", "dataclasses", "typing", "enum"}
        forbidden_names = {"open", "eval", "exec", "compile", "__import__"}
        for source_path in sorted(package.glob("*.py")):
            tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name, allowed_modules, (source_path, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module != "__future__":
                        self.assertTrue(
                            node.module in allowed_modules or node.module == "prigogine.laplace"
                            or node.module.startswith("prigogine.laplace."),
                            (source_path, node.module),
                        )
                elif isinstance(node, ast.Name):
                    self.assertNotIn(node.id, forbidden_names, source_path)
                elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    if node.value.id == "hashlib":
                        self.assertEqual(node.attr, "sha256")
            for node in tree.body:
                allowed = isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                allowed = allowed or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
                allowed = allowed or (isinstance(node, ast.Assign) and constant_assignment(node.value))
                self.assertTrue(allowed, (source_path, type(node).__name__))

    def test_no_disk_write(self):
        package = Path(__import__("prigogine.laplace", fromlist=["answer"]).__file__).parent
        before = {path: path.read_bytes() for path in package.glob("*.py")}
        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            claim = answer(make_world())
        self.assertEqual(claim.status, "entailed")
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        after = {path: path.read_bytes() for path in package.glob("*.py")}
        self.assertEqual(after, before)

    def test_changing_a_used_rule_changes_output_bytes(self):
        original = answer(make_world())
        changed = answer(make_world(rules=(Clause((NOT_P, S)),)))
        self.assertEqual(original.status, "entailed")
        self.assertEqual(changed.status, "unknown")
        self.assertNotEqual(original.proof, changed.proof)

    def test_deleting_a_key_fact_downgrades_entailed_to_unknown(self):
        original = answer(make_world())
        changed = answer(make_world(facts=()))
        self.assertEqual(original.status, "entailed")
        self.assertEqual(changed.status, "unknown")
        self.assertNotEqual(changed.status, "refuted")

    def test_claim_cannot_enter_server_gear(self):
        claim = answer(make_world())
        self.assertNotIsInstance(claim, GearDecision)
        self.assertFalse(hasattr(claim, "server_gear"))
        decision = decide_authorization(server_gear=claim, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")
        package = Path(__import__("prigogine.laplace", fromlist=["answer"]).__file__).parent
        forbidden = ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO")
        for source_path in package.glob("*.py"):
            source = source_path.read_text(encoding="utf-8")
            for term in forbidden:
                self.assertNotIn(term, source, source_path)

    def test_proof_schema_canonical_bytes_and_assumptions(self):
        world = make_world()
        claim = answer(world)
        proof = proof_of(claim)
        self.assertEqual(set(proof), {
            "assumption_entail", "assumption_refute", "claim_only", "facts_hash", "q",
            "rules_hash", "status", "stopped", "theory_clauses", "trace", "world_id",
        })
        self.assertEqual(proof["assumption_entail"], [{"atom": "r", "neg": True}])
        self.assertEqual(proof["assumption_refute"], [{"atom": "r", "neg": False}])
        self.assertEqual(proof["world_id"], "w")
        self.assertTrue(proof["claim_only"])
        self.assertIsNone(proof["stopped"])
        self.assertEqual(claim.proof, canonical_json(proof).encode("utf-8"))
        self.assertFalse(claim.proof.endswith(b"\n"))

    def test_refuted_is_distinct_from_unknown(self):
        claim = answer(make_world(facts=(Literal("r", True),), rules=(), q=R))
        self.assertEqual(claim.status, "refuted")

    def test_empty_rule_is_input_contradiction_at_zero_budget(self):
        claim = answer(make_world(rules=(Clause(()),), max_steps=0))
        self.assertEqual(claim.status, "unknown")
        self.assertEqual(proof_of(claim)["trace"], [{"atom": None, "kind": "input_contradiction"}])

    def test_invalid_structure_and_budgets_have_empty_proof(self):
        world = make_world()
        invalid = (
            {"world_id": "w"},
            dataclasses.replace(world, max_steps=True),
            dataclasses.replace(world, max_nodes=-1),
            dataclasses.replace(world, q=Literal("", False)),
        )
        for value in invalid:
            with self.subTest(value=value):
                claim = answer(value)
                self.assertEqual(claim.status, "unknown")
                self.assertEqual(claim.proof, b"")

    def test_tautology_stays_in_rules_hash_but_not_theory(self):
        original = answer(make_world())
        with_tautology = answer(make_world(rules=(KEY_RULE, Clause((S, Literal("s", True))))))
        self.assertEqual(with_tautology.status, "entailed")
        self.assertNotEqual(original.proof, with_tautology.proof)
        self.assertEqual(len(proof_of(with_tautology)["theory_clauses"]), 2)

    def test_node_and_memory_budgets_are_deterministic(self):
        for changes in ({"max_nodes": 2}, {"max_memory": 0}):
            with self.subTest(changes=changes):
                world = make_world(**changes)
                first = answer(world)
                second = answer(world)
                self.assertEqual(first.status, "unconfirmable")
                self.assertEqual(first, second)
                self.assertEqual(proof_of(first)["stopped"], "budget")

    def test_frozen_types_and_claim_only_construction(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            P.atom = "changed"
        with self.assertRaises(ValueError):
            LaplaceClaim("unknown", False, None, None, None, b"")


if __name__ == "__main__":
    unittest.main()
