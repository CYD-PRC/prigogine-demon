"""L3: declare caller-selected finite worlds with canonical hashes."""
from __future__ import annotations

import ast
import builtins
import hashlib
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import ClosedWorld, Literal, answer
from prigogine.laplace.declare import declare
from tests.test_laplace_l1 import KEY_RULE, NOT_P, P, R, make_world


def declare_key(**changes):
    values = {
        "world_id": "w",
        "facts": (P,),
        "rules": (KEY_RULE,),
        "q": R,
        "max_steps": 32,
        "max_nodes": 32,
        "max_memory": 32,
    }
    values.update(changes)
    return declare(**values)


class LaplaceL3Tests(unittest.TestCase):
    def test_key_fixture_declaration_matches_l1_hashes(self):
        world = declare_key()
        self.assertIsInstance(world, ClosedWorld)
        self.assertEqual(world.facts_hash, "1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d")
        self.assertEqual(world.rules_hash, "f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf")
        claim = answer(world)
        self.assertEqual(claim.status, "entailed")
        self.assertEqual(len(claim.proof), 1049)
        self.assertEqual(
            hashlib.sha256(claim.proof).hexdigest(),
            "a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3",
        )

    def test_declaration_preserves_input_order(self):
        world = declare_key(facts=(R, P))
        expected = make_world(facts=(R, P))
        self.assertEqual(world.facts, (R, P))
        self.assertNotEqual(world.facts, (P, R))
        self.assertEqual(world.facts_hash, expected.facts_hash)
        self.assertEqual(world.rules_hash, expected.rules_hash)

    def test_reordered_facts_have_same_hashes(self):
        first = declare_key(facts=(P, R))
        second = declare_key(facts=(R, P))
        self.assertEqual(first.facts_hash, second.facts_hash)
        self.assertEqual(first.rules_hash, second.rules_hash)

    def test_duplicate_facts_do_not_change_hash(self):
        duplicated = declare_key(facts=(P, P))
        single = declare_key(facts=(P,))
        self.assertEqual(duplicated.facts, (P, P))
        self.assertEqual(duplicated.facts_hash, single.facts_hash)

    def test_two_declarations_identical(self):
        self.assertEqual(declare_key(), declare_key())

    def test_contradictory_facts_can_be_declared(self):
        world = declare_key(facts=(P, NOT_P))
        self.assertIsInstance(world, ClosedWorld)
        claim = answer(world)
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.proof, b"")
        self.assertIsNotNone(claim.world_id)
        self.assertIsNotNone(claim.facts_hash)
        self.assertIsNotNone(claim.rules_hash)

    def test_invalid_declaration_is_none(self):
        cases = (
            {"world_id": ""},
            {"facts": [P]},
            {"max_steps": True},
            {"max_nodes": -1},
            {"facts": (Literal("", False),)},
        )
        for changes in cases:
            with self.subTest(changes=changes):
                self.assertIsNone(declare_key(**changes))

    def test_declare_does_not_answer_or_authorize(self):
        source_path = Path(__import__("prigogine.laplace.declare", fromlist=["declare"]).__file__)
        source = source_path.read_text(encoding="utf-8")
        forbidden = ("answer", "check", "server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO")
        for term in forbidden:
            self.assertNotIn(term, source)
        world = declare_key()
        self.assertNotIsInstance(world, GearDecision)
        self.assertFalse(hasattr(world, "server_gear"))
        decision = decide_authorization(server_gear=world, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")

    def test_declare_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.declare", fromlist=["declare"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name, {"hashlib", "json"})
            elif isinstance(node, ast.ImportFrom):
                self.assertTrue(node.level > 0 or node.module == "__future__")
            elif isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"open", "eval", "exec", "compile", "__import__"})
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "hashlib":
                self.assertEqual(node.attr, "sha256")
        for node in tree.body:
            allowed = isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef))
            allowed = allowed or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
            allowed = allowed or (isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple))
            self.assertTrue(allowed, type(node).__name__)

        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            world = declare_key()
        self.assertIsInstance(world, ClosedWorld)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
