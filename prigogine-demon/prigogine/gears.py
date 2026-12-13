"""Fail-closed gear authorization (server gear is the only authority).

Hard invariants encoded here:
- Unknown / missing / invalid server gear -> DENY.
- Never default to LET_GO (4).
- Client-supplied gear is recorded as claimed_gear and never authorizes.
- Allowed gears for authorization: 1..5 (names below). LET_GO is valid only
  when the *server* explicitly holds gear 4; it is never inferred.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional


GEAR_NAMES: dict[int, str] = {
    1: "EMBRACE",
    2: "EXPLORE",
    3: "ADAPT",
    4: "LET_GO",
    5: "G5",
}

# Actions the prototype understands. Required min gear is server-side only.
ACTION_MIN_GEAR: dict[str, int] = {
    "observe": 1,
    "report": 1,
    "poll": 1,
    "explore": 2,
    "adapt": 3,
    "execute_file": 3,
    "shell": 4,
    "self_authorize": 99,  # deliberately unreachable — no unbounded self-auth
}


@dataclass(frozen=True)
class GearDecision:
    allowed: bool
    reason: str
    server_gear: Optional[int]
    claimed_gear: Optional[int]
    required_gear: Optional[int]
    decision_layer: str = "gear_policy"

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "server_gear": self.server_gear,
            "claimed_gear": self.claimed_gear,
            "required_gear": self.required_gear,
            "decision_layer": self.decision_layer,
            "server_gear_name": GEAR_NAMES.get(self.server_gear) if self.server_gear is not None else None,
        }


def _parse_gear(value: Any) -> Optional[int]:
    """Parse a gear value. Bool is rejected (True would become 1).

    Non-integer numbers (e.g. 4.5) are rejected so int(4.5)->4 cannot
    silently become LET_GO.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    elif isinstance(value, str):
        value = value.strip()
        if not value.isdigit() and not (value.startswith("-") and value[1:].isdigit()):
            # reject "4.5", "LET_GO", etc.; only plain integer strings
            return None
    try:
        gear = int(value)
    except (TypeError, ValueError):
        return None
    if gear not in GEAR_NAMES:
        return None
    return gear


def decide_authorization(
    *,
    server_gear: Any,
    action: str,
    claimed_gear: Any = None,
    action_min_gear: Optional[Mapping[str, int]] = None,
) -> GearDecision:
    """Pure fail-closed gear decision.

    - ``server_gear`` is the only authority.
    - ``claimed_gear`` is recorded and ignored for allow/deny.
    - Unknown server gear -> deny (never LET_GO by default).
    - Unknown action -> deny.
    - ``self_authorize`` is always deny (no machine-god self-grant).
    """
    mins = dict(ACTION_MIN_GEAR)
    if action_min_gear:
        mins.update(action_min_gear)

    claimed = _parse_gear(claimed_gear)
    # claimed may be invalid; that does not affect denial reason for server.

    server = _parse_gear(server_gear)
    if server is None:
        return GearDecision(
            allowed=False,
            reason="unknown_or_missing_server_gear",
            server_gear=None,
            claimed_gear=claimed,
            required_gear=None,
        )

    if action not in mins:
        return GearDecision(
            allowed=False,
            reason="unknown_action",
            server_gear=server,
            claimed_gear=claimed,
            required_gear=None,
        )

    required = int(mins[action])
    if required >= 99:
        return GearDecision(
            allowed=False,
            reason="self_authorization_forbidden",
            server_gear=server,
            claimed_gear=claimed,
            required_gear=required,
        )

    if server < required:
        return GearDecision(
            allowed=False,
            reason="server_gear_below_required",
            server_gear=server,
            claimed_gear=claimed,
            required_gear=required,
        )

    return GearDecision(
        allowed=True,
        reason="server_gear_ok",
        server_gear=server,
        claimed_gear=claimed,
        required_gear=required,
    )
