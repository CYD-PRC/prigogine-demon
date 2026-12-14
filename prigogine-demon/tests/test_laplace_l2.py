"""L2: byte-exact recomputation checks for L1 snapshot proofs."""
from __future__ import annotations

import ast
import builtins
import dataclasses
import hashlib
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import answer
from prigogine.laplace.check import check
from tests.test_laplace_l1 import make_world


class LaplaceL2Tests(unittest.TestCase):
    def test_key_fixture_proof_checks(self):
        world = make_world()
        expected = answer(world)
        claim = check(world, expected.proof)
        self.assertEqual(claim.status, "entailed")
        self.assertTrue(claim.claim_only)
        self.assertEqual(claim, expected)
        self.assertEqual(claim.proof, expected.proof)
        self.assertEqual(len(claim.proof), 1049)
        self.assertEqual(
            hashlib.sha256(claim.proof).hexdigest(),
            "a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3",
        )

    def test_two_checks_identical(self):
        world = make_world()
        proof = answer(world).proof
        first = check(world, proof)
        second = check(world, proof)
        self.assertEqual(first, second)
        self.assertEqual(first.proof, second.proof)

    def test_tampered_proof_is_unknown(self):
        world = make_world()
        tampered = bytearray(answer(world).proof)
        tampered[len(tampered) // 2] ^= 1
        claim = check(world, bytes(tampered))
        self.assertEqual(claim.status, "unknown")
        self.assertTrue(claim.claim_only)
        self.assertEqual(claim.proof, b"")
        self.assertEqual(claim.world_id, world.world_id)
        self.assertEqual(claim.facts_hash, world.facts_hash)
        self.assertEqual(claim.rules_hash, world.rules_hash)

    def test_proof_from_another_snapshot_is_unknown(self):
        key_world = make_world()
        other_proof = answer(make_world(facts=())).proof
        claim = check(key_world, other_proof)
        self.assertEqual(claim.status, "unknown")
        self.assertEqual(claim.proof, b"")
        self.assertEqual(claim.facts_hash, key_world.facts_hash)

    def test_trailing_newline_is_unknown(self):
        world = make_world()
        claim = check(world, answer(world).proof + b"\n")
        self.assertEqual(claim.status, "unknown")
        self.assertEqual(claim.proof, b"")

    def test_unverified_world_has_empty_proof(self):
        world = make_world()
        proof = answer(world).proof
        changed = ("0" if world.facts_hash[0] != "0" else "1") + world.facts_hash[1:]
        for value in ("", changed):
            with self.subTest(value=value):
                invalid_world = dataclasses.replace(world, facts_hash=value)
                claim = check(invalid_world, proof)
                self.assertEqual(claim.status, "unknown")
                self.assertEqual(claim.proof, b"")
                self.assertIsNone(claim.world_id)
                self.assertIsNone(claim.facts_hash)
                self.assertIsNone(claim.rules_hash)

    def test_non_bytes_proof_is_unknown(self):
        world = make_world()
        proof = answer(world).proof
        for value in (None, proof.decode("utf-8"), bytearray(proof)):
            with self.subTest(type=type(value).__name__):
                claim = check(world, value)
                self.assertEqual(claim.status, "unknown")
                self.assertEqual(claim.proof, b"")
                self.assertIsNone(claim.world_id)
                self.assertIsNone(claim.facts_hash)
                self.assertIsNone(claim.rules_hash)

    def test_check_cannot_enter_server_gear(self):
        world = make_world()
        claim = check(world, answer(world).proof)
        self.assertNotIsInstance(claim, GearDecision)
        self.assertFalse(hasattr(claim, "server_gear"))
        decision = decide_authorization(server_gear=claim, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")
        source = Path(__import__("prigogine.laplace.check", fromlist=["check"]).__file__).read_text(encoding="utf-8")
        for term in ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO"):
            self.assertNotIn(term, source)

    def test_check_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.check", fromlist=["check"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.fail("absolute import is not used by check.py")
            elif isinstance(node, ast.ImportFrom):
                self.assertTrue(node.level > 0 or node.module == "__future__")
            elif isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"open", "eval", "exec", "compile", "__import__"})
        for node in tree.body:
            allowed = isinstance(node, (ast.ImportFrom, ast.FunctionDef))
            allowed = allowed or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
            allowed = allowed or (isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple))
            self.assertTrue(allowed, type(node).__name__)

        world = make_world()
        proof = answer(world).proof
        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            claim = check(world, proof)
        self.assertEqual(claim.status, "entailed")
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
