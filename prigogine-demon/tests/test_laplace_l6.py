"""L6: compare originally selected contents with a later world and claim."""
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
from prigogine.laplace.recheck import recheck
from prigogine.laplace.replay import replay
from tests.test_laplace_l1 import KEY_RULE, NOT_P, P, R, S
from tests.test_laplace_l4 import conclude_key


def replay_key(world, claim, **changes):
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
    return replay(**values, world=world, claim=claim)


class LaplaceL6Tests(unittest.TestCase):
    def test_key_fixture_contents_replay(self):
        world, claim = conclude_key()
        result = replay_key(world, claim)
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

    def test_two_replays_identical(self):
        world, claim = conclude_key()
        first = replay_key(world, claim)
        second = replay_key(world, claim)
        self.assertEqual(first, second)
        self.assertEqual(first.proof, second.proof)

    def test_reordered_facts_still_replay(self):
        world, claim = conclude_key()
        for facts in ((P,), (P, P)):
            with self.subTest(facts=facts):
                self.assertEqual(replay_key(world, claim, facts=facts), claim)

    def test_changed_contents_are_unknown(self):
        world, claim = conclude_key()
        result = replay_key(world, claim, facts=())
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_changed_budget_is_unknown(self):
        world, claim = conclude_key()
        changed_world = dataclasses.replace(world, max_steps=64)
        self.assertEqual(recheck(changed_world, claim), claim)
        result = replay_key(changed_world, claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, changed_world.world_id)
        self.assertEqual(result.facts_hash, changed_world.facts_hash)
        self.assertEqual(result.rules_hash, changed_world.rules_hash)

    def test_changed_query_is_unknown(self):
        world, claim = conclude_key()
        changed_world = dataclasses.replace(world, q=S)
        result = replay_key(changed_world, claim)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.facts_hash, changed_world.facts_hash)

    def test_changed_claim_is_unknown(self):
        world, claim = conclude_key()
        changed = dataclasses.replace(claim, status="refuted")
        result = replay_key(world, changed)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.proof, b"")
        self.assertEqual(result.world_id, world.world_id)
        self.assertEqual(result.facts_hash, world.facts_hash)
        self.assertEqual(result.rules_hash, world.rules_hash)

    def test_declaration_failure_is_none(self):
        world, claim = conclude_key()
        result = replay_key(world, claim, world_id="")
        self.assertIsNone(result)
        self.assertNotIsInstance(result, LaplaceClaim)
        self.assertIsNone(replay_key(None, None, world_id=""))

    def test_unverified_world_has_empty_proof(self):
        world, claim = conclude_key()
        changed = ("0" if world.facts_hash[0] != "0" else "1") + world.facts_hash[1:]
        for value in ("", changed):
            with self.subTest(value=value):
                invalid_world = dataclasses.replace(world, facts_hash=value)
                result = replay_key(invalid_world, claim)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_non_claim_is_unknown(self):
        world, claim = conclude_key()
        for value in (None, {}, claim.proof):
            with self.subTest(type=type(value).__name__):
                result = replay_key(world, value)
                self.assertEqual(result.status, "unknown")
                self.assertEqual(result.proof, b"")
                self.assertIsNone(result.world_id)
                self.assertIsNone(result.facts_hash)
                self.assertIsNone(result.rules_hash)

    def test_contradictory_unknown_pair_replays(self):
        world, claim = conclude_key(facts=(P, NOT_P))
        self.assertEqual(claim.status, "unknown")
        self.assertNotEqual(claim.proof, b"")
        result = replay_key(world, claim, facts=(P, NOT_P))
        self.assertEqual(result, claim)
        self.assertEqual(result.status, "unknown")
        self.assertNotEqual(result.proof, b"")

    def test_replay_does_not_authorize(self):
        source = Path(__import__("prigogine.laplace.replay", fromlist=["replay"]).__file__).read_text(encoding="utf-8")
        for term in ("server_gear", "decide_authorization", "self_authorize", "GearDecision", "LET_GO"):
            self.assertNotIn(term, source)
        world, claim = conclude_key()
        result = replay_key(world, claim)
        self.assertNotIsInstance(result, GearDecision)
        self.assertFalse(hasattr(result, "server_gear"))
        decision = decide_authorization(server_gear=result, action="shell")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unknown_or_missing_server_gear")

    def test_replay_import_scan_and_no_disk_write(self):
        source_path = Path(__import__("prigogine.laplace.replay", fromlist=["replay"]).__file__)
        before = source_path.read_bytes()
        tree = ast.parse(before.decode("utf-8"), filename=str(source_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.fail("absolute import is not used by replay.py")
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
            result = replay_key(world, claim)
        self.assertEqual(result, claim)
        self.assertEqual(file_open.call_count, 0)
        self.assertEqual(write_bytes.call_count, 0)
        self.assertEqual(write_text.call_count, 0)
        self.assertEqual(source_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
