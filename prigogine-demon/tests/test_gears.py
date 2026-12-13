"""Fail-closed gear decision tests."""

from __future__ import annotations

import unittest

from prigogine.gears import decide_authorization, GEAR_NAMES


class TestGearFailClosed(unittest.TestCase):
    def test_unknown_server_gear_denies(self):
        d = decide_authorization(server_gear=99, action="observe")
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason, "unknown_or_missing_server_gear")

    def test_none_server_gear_denies(self):
        d = decide_authorization(server_gear=None, action="observe")
        self.assertFalse(d.allowed)

    def test_bool_server_gear_denies(self):
        # True must not become gear 1
        d = decide_authorization(server_gear=True, action="observe")
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason, "unknown_or_missing_server_gear")

    def test_string_garbage_denies(self):
        d = decide_authorization(server_gear="LET_GO", action="observe")
        self.assertFalse(d.allowed)

    def test_never_defaults_to_let_go(self):
        for bad in (None, "", "x", -1, 0, 6, 4.5, True, False, {}, []):
            d = decide_authorization(server_gear=bad, action="shell")
            self.assertFalse(d.allowed, msg=repr(bad))
            self.assertNotEqual(d.server_gear, 4)

    def test_claimed_gear_ignored_for_auth(self):
        # Client claims LET_GO but server is EMBRACE -> still deny shell
        d = decide_authorization(
            server_gear=1,
            action="shell",
            claimed_gear=4,
        )
        self.assertFalse(d.allowed)
        self.assertEqual(d.claimed_gear, 4)
        self.assertEqual(d.server_gear, 1)
        self.assertEqual(d.reason, "server_gear_below_required")

    def test_claimed_let_go_cannot_raise_server(self):
        d = decide_authorization(
            server_gear=2,
            action="adapt",
            claimed_gear=4,
        )
        self.assertFalse(d.allowed)
        self.assertEqual(d.server_gear, 2)

    def test_server_let_go_allows_shell(self):
        d = decide_authorization(server_gear=4, action="shell", claimed_gear=1)
        self.assertTrue(d.allowed)
        self.assertEqual(d.server_gear, 4)
        self.assertEqual(d.claimed_gear, 1)

    def test_self_authorize_always_denied(self):
        for g in GEAR_NAMES:
            d = decide_authorization(server_gear=g, action="self_authorize")
            self.assertFalse(d.allowed)
            self.assertEqual(d.reason, "self_authorization_forbidden")

    def test_unknown_action_denied(self):
        d = decide_authorization(server_gear=5, action="launch_nukes")
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason, "unknown_action")

    def test_server_gear_ok_observe_at_1(self):
        d = decide_authorization(server_gear=1, action="observe")
        self.assertTrue(d.allowed)


if __name__ == "__main__":
    unittest.main()
