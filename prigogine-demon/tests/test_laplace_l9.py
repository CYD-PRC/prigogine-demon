"""L9: coherence of a presented world with its attached closedness and claim."""
from __future__ import annotations

import ast
import builtins
import dataclasses
import hashlib
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import Clause, ClosedWorld, LaplaceClaim, Literal, answer
from prigogine.laplace.cohere import cohere
from prigogine.laplace.recheck import recheck
from tests.test_laplace_l1 import KEY_RULE, NOT_P, P, R, S
from tests.test_laplace_l4 import conclude_key
from tests.test_laplace_l6 import replay_key
from tests.test_laplace_l7 import EXPECTED_CLOSEDNESS, closedness_key
from tests.test_laplace_l8 import corroborate_key


NOT_S = Literal("s", True)
S_RULE = Clause((NOT_S, R))


class LaplaceL9Tests(unittest.TestCase):
    def test_key_fixture_cohere(self):
        world, claim = conclude_key()
        closedness = closedness_key()
        self.assertEqual(len(closedness), 251)
        self.assertEqual(
            hashlib.sha256(closedness).hexdigest(),
            "7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e",
        )
        result = cohere(world, closedness, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "entailed")
        self.assertTrue(result.claim_only)
        self.assertEqual(len(result.proof), 1049)
        self.assertEqual(
            hashlib.sha256(result.proof).hexdigest(),
            "a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3",
        )

    def test_two_coheres_identical(self):
        world, claim = conclude_key()
        first = cohere(world, EXPECTED_CLOSEDNESS, claim)
        second = cohere(world, EXPECTED_CLOSEDNESS, claim)
        self.assertEqual(first, second)
        self.assertEqual(first.proof, second.proof)

    def test_reordered_world_same_closedness(self):
        facts = (P, S)
        rules = (KEY_RULE, S_RULE)
        world, claim = conclude_key(facts=facts, rules=rules)
        closedness = closedness_key(facts=facts, rules=rules)
        variants = (
            dataclasses.replace(world, facts=(S, P)),
            dataclasses.replace(world, facts=(P, S, P)),
            dataclasses.replace(world, rules=tuple(reversed(rules))),
            dataclasses.replace(world, facts=(S, P, S), rules=tuple(reversed(rules))),
        )
        for variant in variants:
            with self.subTest(facts=variant.facts, rules=variant.rules):
                result = cohere(variant, closedness, claim)
                self.assertEqual(result, claim)
                self.assertEqual(result.status, "entailed")

    def test_self_consistent_other_declaration_coheres(self):
        world, claim = conclude_key()
        other_world = dataclasses.replace(world, max_steps=64)
        other_closedness = closedness_key(max_steps=64)
        original = corroborate_key(other_world, other_closedness, claim)
        self.assertEqual(original.status, "unknown")
        self.assertEqual(original.proof, b"")
        result = cohere(other_world, other_closedness, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "entailed")

    def test_closedness_not_this_world_is_unknown(self):
        world, claim = conclude_key()
        other_closedness = closedness_key(max_steps=64)
        self.assertEqual(replay_key(world, claim), claim)
        result = cohere(world, other_closedness, claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_presented_world_budget_differs_from_closedness_is_unknown(self):
        world, claim = conclude_key()
        other_world = dataclasses.replace(world, max_steps=64)
        self.assertEqual(recheck(other_world, claim), claim)
        result = cohere(other_world, EXPECTED_CLOSEDNESS, claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, other_world.world_id)
        self.assertEqual(result.facts_hash, other_world.facts_hash)
        self.assertEqual(result.rules_hash, other_world.rules_hash)

    def test_changed_claim_is_unknown(self):
        world, claim = conclude_key()
        changed = dataclasses.replace(claim, status="refuted")
        result = cohere(world, EXPECTED_CLOSEDNESS, changed)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")

    def test_trailing_newline_closedness_is_unknown(self):
        world, claim = conclude_key()
        result = cohere(world, EXPECTED_CLOSEDNESS + b"\n", claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")

    def test_unverified_world_returns_seen_not_none(self):
        world, claim = conclude_key()
        invalid = dataclasses.replace(world, world_id="")
        own_declaration = corroborate_key(
            invalid,
            EXPECTED_CLOSEDNESS,
            claim,
            world_id=invalid.world_id,
            facts=invalid.facts,
            rules=invalid.rules,
            q=invalid.q,
            max_steps=invalid.max_steps,
            max_nodes=invalid.max_nodes,
            max_memory=invalid.max_memory,
        )
        self.assertIsNone(own_declaration)
        result = cohere(invalid, EXPECTED_CLOSEDNESS, claim)
        self.assertIsNotNone(result)
        self.assertEqual(result, answer(invalid))
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertIsNone(result.world_id)
        self.assertIsNone(result.facts_hash)
        self.assertIsNone(result.rules_hash)

        bad_hash = dataclasses.replace(world, facts_hash="0" * 64)
        self.assertEqual(cohere(bad_hash, EXPECTED_CLOSEDNESS, claim), answer(bad_hash))

    def test_non_world_is_unknown(self):
        world, claim = conclude_key()

        class WorldSubclass(ClosedWorld):
            pass

        subclass = WorldSubclass(**{
            field.name: getattr(world, field.name) for field in dataclasses.fields(world)
        })
        for value in (None, {}, "world", subclass):
            with self.subTest(type=type(value).__name__):
                result = cohere(value, EXPECTED_CLOSEDNESS, claim)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_non_bytes_closedness_is_unknown(self):
        world, claim = conclude_key()
        for value in (bytearray(EXPECTED_CLOSEDNESS), EXPECTED_CLOSEDNESS.decode("utf-8"), None):
            with self.subTest(type=type(value).__name__):
                result = cohere(world, value, claim)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_non_claim_is_unknown(self):
        world, claim = conclude_key()
        for value in (None, {}, claim.proof):
            with self.subTest(type=type(value).__name__):
                result = cohere(world, EXPECTED_CLOSEDNESS, value)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_contradictory_unknown_pair_coheres(self):
        world, claim = conclude_key(facts=(P, NOT_P))
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.proof, b"")
        reversed_world = dataclasses.replace(world, facts=tuple(reversed(world.facts)))
        closedness = closedness_key(facts=(P, NOT_P))
        result = cohere(reversed_world, closedness, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "unknown")
        self.assertNotEqual(result.proof, b"")

    def test_unconfirmable_pair_coheres(self):
        world, claim = conclude_key(max_steps=0)
        self.assertEqual(claim.status, "unconfirmable")
        closedness = closedness_key(max_steps=0)
        result = cohere(world, closedness, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "unconfirmable")

    def test_cohere_does_not_authorize(self):
        source = Path(__import__("prigogine.laplace.cohere", fromlist=["cohere"]).__file__).read_text(encoding="utf-8")
        for term in ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO"):
            self.assertNotIn(term, source)
        world, claim = conclude_key()
        result = cohere(world, EXPECTED_CLOSEDNESS, claim)
        self.assertNotIsInstance(result, GearDecision)
        self.assertFalse(hasattr(result, "server_gear"))
        decision = decide_authorization(server_gear=result, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")

    def test_cohere_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.cohere", fromlist=["cohere"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.fail("absolute import is not used by cohere.py")
            elif isinstance(node, ast.ImportFrom):
                self.assertTrue(node.level > 0 or node.module == "__future__")
            elif isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"open", "eval", "exec", "compile", "__import__"})
        for node in tree.body:
            allowed = isinstance(node, (ast.ImportFrom, ast.FunctionDef))
            allowed = allowed or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
            allowed = allowed or (isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple))
            self.assertTrue(allowed, type(node).__name__)

        world, claim = conclude_key()
        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            result = cohere(world, EXPECTED_CLOSEDNESS, claim)
        self.assertEqual(result, claim)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
