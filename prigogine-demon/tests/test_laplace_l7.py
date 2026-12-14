"""L7: canonical closedness proofs and attestation of complete claims."""
from __future__ import annotations

import ast
import builtins
import dataclasses
import hashlib
from pathlib import Path
import unittest
from unittest import mock

from prigogine.gears import GearDecision, decide_authorization
from prigogine.laplace import LaplaceClaim
from prigogine.laplace.closedness import attest, closedness_proof
from prigogine.laplace.recheck import recheck
from tests.test_laplace_l1 import KEY_RULE, NOT_P, P, R
from tests.test_laplace_l4 import conclude_key


EXPECTED_CLOSEDNESS = b'{"facts_hash":"1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d","max_memory":32,"max_nodes":32,"max_steps":32,"q":{"atom":"r","neg":false},"rules_hash":"f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf","world_id":"w"}'


def closedness_key(**changes):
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
    return closedness_proof(**values)


def attest_key(closedness, claim, **changes):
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
    return attest(**values, closedness=closedness, claim=claim)


class LaplaceL7Tests(unittest.TestCase):
    def test_key_fixture_closedness_proof(self):
        proof = closedness_key()
        self.assertEqual(proof, EXPECTED_CLOSEDNESS)
        self.assertEqual(len(proof), 251)
        self.assertEqual(
            hashlib.sha256(proof).hexdigest(),
            "7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e",
        )
        self.assertFalse(proof.endswith(b"\n"))

    def test_key_fixture_attest(self):
        _, claim = conclude_key()
        result = attest_key(EXPECTED_CLOSEDNESS, claim)
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "entailed")
        self.assertTrue(result.claim_only)
        self.assertEqual(len(result.proof), 1049)
        self.assertEqual(
            hashlib.sha256(result.proof).hexdigest(),
            "a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3",
        )

    def test_two_attests_identical(self):
        _, claim = conclude_key()
        first = attest_key(EXPECTED_CLOSEDNESS, claim)
        second = attest_key(EXPECTED_CLOSEDNESS, claim)
        self.assertEqual(first, second)
        self.assertEqual(first.proof, second.proof)

    def test_reordered_facts_same_closedness(self):
        _, claim = conclude_key()
        for facts in ((P,), (P, P)):
            with self.subTest(facts=facts):
                proof = closedness_key(facts=facts)
                self.assertEqual(proof, EXPECTED_CLOSEDNESS)
                self.assertEqual(attest_key(proof, claim, facts=facts), claim)

    def test_changed_budget_closedness_is_unknown(self):
        world, claim = conclude_key()
        changed_world = dataclasses.replace(world, max_steps=64)
        self.assertEqual(recheck(changed_world, claim), claim)
        changed = EXPECTED_CLOSEDNESS.replace(b'"max_steps":32', b'"max_steps":64')
        result = attest_key(changed, claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_changed_query_closedness_is_unknown(self):
        _, claim = conclude_key()
        changed = EXPECTED_CLOSEDNESS.replace(b'"atom":"r"', b'"atom":"s"')
        result = attest_key(changed, claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")

    def test_changed_claim_is_unknown(self):
        world, claim = conclude_key()
        changed = dataclasses.replace(claim, status="refuted")
        result = attest_key(EXPECTED_CLOSEDNESS, changed)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_trailing_newline_closedness_is_unknown(self):
        _, claim = conclude_key()
        result = attest_key(EXPECTED_CLOSEDNESS + b"\n", claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")

    def test_declaration_failure_is_none(self):
        self.assertIsNone(closedness_key(world_id=""))
        _, claim = conclude_key()
        result = attest_key(EXPECTED_CLOSEDNESS, claim, world_id="")
        self.assertIsNone(result)
        self.assertNotIsInstance(result, LaplaceClaim)
        self.assertIsNone(attest_key(None, None, world_id=""))

    def test_non_bytes_closedness_is_unknown(self):
        _, claim = conclude_key()
        for value in (bytearray(EXPECTED_CLOSEDNESS), EXPECTED_CLOSEDNESS.decode("utf-8"), None):
            with self.subTest(type=type(value).__name__):
                result = attest_key(value, claim)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_non_claim_is_unknown(self):
        _, claim = conclude_key()
        for value in (None, {}, claim.proof):
            with self.subTest(type=type(value).__name__):
                result = attest_key(EXPECTED_CLOSEDNESS, value)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_contradictory_unknown_pair_attests(self):
        _, claim = conclude_key(facts=(P, NOT_P))
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.proof, b"")
        proof = closedness_key(facts=(P, NOT_P))
        result = attest_key(proof, claim, facts=(P, NOT_P))
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "unknown")
        self.assertNotEqual(result.proof, b"")

    def test_attest_does_not_authorize(self):
        source = Path(__import__("prigogine.laplace.closedness", fromlist=["attest"]).__file__).read_text(encoding="utf-8")
        for term in ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO"):
            self.assertNotIn(term, source)
        _, claim = conclude_key()
        result = attest_key(EXPECTED_CLOSEDNESS, claim)
        self.assertNotIsInstance(result, GearDecision)
        self.assertFalse(hasattr(result, "server_gear"))
        decision = decide_authorization(server_gear=result, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")

    def test_closedness_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.closedness", fromlist=["attest"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertEqual(alias.name, "json")
            elif isinstance(node, ast.ImportFrom):
                self.assertTrue(node.level > 0 or node.module == "__future__")
            elif isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"open", "eval", "exec", "compile", "__import__"})
        for node in tree.body:
            allowed = isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef))
            allowed = allowed or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
            allowed = allowed or (isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple))
            self.assertTrue(allowed, type(node).__name__)

        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            proof = closedness_key()
        self.assertEqual(proof, EXPECTED_CLOSEDNESS)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)

        _, claim = conclude_key()
        with mock.patch.object(builtins, "open", side_effect=AssertionError("disk access")) as file_open, \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("disk access")) as write_bytes, \
                mock.patch.object(Path, "write_text", side_effect=AssertionError("disk access")) as write_text:
            result = attest_key(proof, claim)
        self.assertEqual(result, claim)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
