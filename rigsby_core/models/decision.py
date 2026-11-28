"""Claude's decision for one step, as the server sends it to laptops for display."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .action import Action


@dataclass
class Decision:
    screen_summary: str
    progress: str
    action: Action
    sensitive: bool
    sensitive_reason: str | None
    see_screen_next: bool = True


def decision_to_json(decision: Decision) -> dict[str, Any]:
    return {"screen_summary": decision.screen_summary, "progress": decision.progress,
            "action": {"type": decision.action.type, **decision.action.params},
            "sensitive": decision.sensitive, "sensitive_reason": decision.sensitive_reason,
            "see_screen_next": decision.see_screen_next}


def decision_from_json(data: dict[str, Any]) -> Decision:
    """For display on the laptop; trusts the server, so it does not re-validate the action."""
    params = dict(data.get("action") or {})
    return Decision(
        screen_summary=data.get("screen_summary", ""), progress=data.get("progress", ""),
        action=Action(params.pop("type", "unknown"), params), sensitive=bool(data.get("sensitive")),
        sensitive_reason=data.get("sensitive_reason"), see_screen_next=bool(data.get("see_screen_next", True)),
    )
