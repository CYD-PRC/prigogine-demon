"""L4: one pure call joining declaration, answer and proof checking."""
from __future__ import annotations

import ast
import builtins
import hashlib
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import ClosedWorld, LaplaceClaim, Literal, answer
from prigogine.laplace.check import check
from prigogine.laplace.conclude import conclude
from prigogine.laplace.declare import declare
from tests.test_laplace_l1 import KEY_RULE, NOT_P, P, R
from tests.test_laplace_l3 import declare_key


def conclude_key(**changes):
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
    return conclude(**values)


class LaplaceL4Tests(unittest.TestCase):
    def test_key_fixture_conclusion_matches_signed_proof(self):
        result = conclude_key()
        self.assertIsInstance(result, tuple)
        world, claim = result
        self.assertIsInstance(world, ClosedWorld)
        self.assertIsInstance(claim, LaplaceClaim)
        self.assertEqual(world, declare_key())
        self.assertEqual(world.facts_hash, "1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d")
        self.assertEqual(world.rules_hash, "f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf")
        self.assertEqual(claim.status, "entailed")
        self.assertTrue(claim.claim_only)
        self.assertEqual(len(claim.proof), 1049)
        self.assertEqual(
            hashlib.sha256(claim.proof).hexdigest(),
            "a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3",
        )
        self.assertEqual(claim, answer(world))
        self.assertEqual(claim, check(world, claim.proof))

    def test_conclusion_keeps_declared_world_with_claim(self):
        world, claim = conclude_key()
        self.assertEqual(claim.world_id, world.world_id)
        self.assertEqual(claim.facts_hash, world.facts_hash)
        self.assertEqual(claim.rules_hash, world.rules_hash)

    def test_conclusion_preserves_input_order(self):
        world, _ = conclude_key(facts=(R, P))
        self.assertEqual(world.facts, (R, P))
        self.assertNotEqual(world.facts, (P, R))

    def test_two_conclusions_identical(self):
        self.assertEqual(conclude_key(), conclude_key())

    def test_contradictory_facts_conclude_unknown(self):
        result = conclude_key(facts=(P, NOT_P))
        self.assertIsNotNone(result)
        _, claim = result
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.proof, b"")
        self.assertIsNotNone(claim.world_id)
        self.assertIsNotNone(claim.facts_hash)
        self.assertIsNotNone(claim.rules_hash)

    def test_invalid_conclusion_is_none(self):
        cases = (
            {"world_id": ""},
            {"facts": [P]},
            {"max_steps": True},
            {"max_nodes": -1},
            {"facts": (Literal("", False),)},
        )
        for changes in cases:
            with self.subTest(changes=changes):
                result = conclude_key(**changes)
                self.assertIsNone(result)
                self.assertNotIsInstance(result, LaplaceClaim)
                self.assertNotIsInstance(result, tuple)

    def test_conclude_does_not_authorize(self):
        source = Path(__import__("prigogine.laplace.conclude", fromlist=["conclude"]).__file__).read_text(encoding="utf-8")
        for term in ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO"):
            self.assertNotIn(term, source)
        world, claim = conclude_key()
        self.assertNotIsInstance(world, GearDecision)
        self.assertNotIsInstance(claim, GearDecision)
        self.assertFalse(hasattr(world, "server_gear"))
        self.assertFalse(hasattr(claim, "server_gear"))
        decision = decide_authorization(server_gear=claim, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")

    def test_conclude_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.conclude", fromlist=["conclude"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.fail("absolute import is not used by conclude.py")
            elif isinstance(node, ast.ImportFrom):
                self.assertTrue(node.level > 0 or node.module == "__future__")
            elif isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"open", "eval", "exec", "compile", "__import__"})
        for node in tree.body:
            allowed = isinstance(node, (ast.ImportFrom, ast.FunctionDef))
            allowed = allowed or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
            allowed = allowed or (isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple))
            self.assertTrue(allowed, type(node).__name__)

        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            result = conclude_key()
        self.assertIsNotNone(result)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)

    def test_declaration_failure_is_not_an_unknown_claim(self):
        result = conclude_key(world_id="")
        self.assertIsNone(result)
        self.assertNotIsInstance(result, LaplaceClaim)
        self.assertNotIsInstance(result, tuple)


if __name__ == "__main__":
    unittest.main()
