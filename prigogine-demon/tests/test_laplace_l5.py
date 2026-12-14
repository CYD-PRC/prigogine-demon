"""L5: recompute and compare a complete world/claim pair."""
from __future__ import annotations

import ast
import builtins
import dataclasses
import hashlib
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import LaplaceClaim, Literal, answer
from prigogine.laplace.recheck import recheck
from tests.test_laplace_l1 import NOT_P, P, make_world
from tests.test_laplace_l4 import conclude_key


class LaplaceL5Tests(unittest.TestCase):
    def test_key_fixture_pair_rechecks(self):
        world, claim = conclude_key()
        result = recheck(world, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "entailed")
        self.assertTrue(result.claim_only)
        self.assertEqual(len(result.proof), 1049)
        self.assertEqual(
            hashlib.sha256(result.proof).hexdigest(),
            "a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3",
        )
        self.assertEqual(result.facts_hash, "1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d")
        self.assertEqual(result.rules_hash, "f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf")

    def test_two_rechecks_identical(self):
        world, claim = conclude_key()
        first = recheck(world, claim)
        second = recheck(world, claim)
        self.assertEqual(first, second)
        self.assertEqual(first.proof, second.proof)

    def test_changed_status_is_unknown(self):
        world, claim = conclude_key()
        changed = dataclasses.replace(claim, status="refuted")
        result = recheck(world, changed)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_changed_snapshot_field_is_unknown(self):
        world, claim = conclude_key()
        changed = dataclasses.replace(claim, world_id="another")
        result = recheck(world, changed)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_tampered_proof_is_unknown(self):
        world, claim = conclude_key()
        tampered = bytearray(claim.proof)
        tampered[len(tampered) // 2] ^= 1
        changed = dataclasses.replace(claim, proof=bytes(tampered))
        result = recheck(world, changed)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_claim_from_another_snapshot_is_unknown(self):
        world, _ = conclude_key()
        other = answer(make_world(facts=()))
        result = recheck(world, other)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.facts_hash, world.facts_hash)

    def test_unverified_world_has_empty_proof(self):
        world, claim = conclude_key()
        changed = ("0" if world.facts_hash[0] != "0" else "1") + world.facts_hash[1:]
        for value in ("", changed):
            with self.subTest(value=value):
                invalid_world = dataclasses.replace(world, facts_hash=value)
                result = recheck(invalid_world, claim)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_non_claim_is_unknown(self):
        world, claim = conclude_key()
        for value in (None, {}, claim.proof):
            with self.subTest(type=type(value).__name__):
                result = recheck(world, value)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_contradictory_unknown_pair_rechecks(self):
        world, claim = conclude_key(facts=(P, NOT_P))
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.proof, b"")
        result = recheck(world, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "unknown")
        self.assertNotEqual(result.proof, b"")

    def test_recheck_does_not_authorize(self):
        source = Path(__import__("prigogine.laplace.recheck", fromlist=["recheck"]).__file__).read_text(encoding="utf-8")
        for term in ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO"):
            self.assertNotIn(term, source)
        world, claim = conclude_key()
        result = recheck(world, claim)
        self.assertNotIsInstance(result, GearDecision)
        self.assertFalse(hasattr(result, "server_gear"))
        decision = decide_authorization(server_gear=result, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")

    def test_recheck_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.recheck", fromlist=["recheck"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.fail("absolute import is not used by recheck.py")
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
            result = recheck(world, claim)
        self.assertEqual(result, claim)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
