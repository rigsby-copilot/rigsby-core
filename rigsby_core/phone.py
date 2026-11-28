"""Typed API for Rigsby Operator. One method per phone endpoint, no decision-making."""

from __future__ import annotations

from typing import Any

from rigsby_core.models.observation import DeviceInfo, Screenshot, UiTree
from rigsby_core.connection import Connection


class Phone:
    """On the server, `connection` is the phone's WebSocket (server.phone_link.PhoneLink); on a laptop,
    it goes through the server (client.server_link.RemotePhoneConnection)."""

    def __init__(self, connection: Connection):
        self.conn = connection

    def close(self) -> None:
        self.conn.close()

    # Reads: safe to retry.
    def health(self) -> dict[str, Any]:
        return self.conn.health()

    def device_info(self) -> DeviceInfo:
        return DeviceInfo.from_json(self.conn.call("/device/info", retries=2))

    def screenshot(self) -> Screenshot:
        meta, png = self.conn.call("/screen/capture", binary=True, retries=2, timeout=30.0)
        return Screenshot(png=png, width=meta["width"], height=meta["height"], timestamp_ms=meta["timestamp_ms"])

    def ui_tree(self) -> UiTree:
        return UiTree.from_json(self.conn.call("/ui/tree", retries=2))

    def lock_state(self) -> dict[str, Any]:
        """{locked, secure, screen_on, pattern_saved, pattern_paused, app_prompt, app_prompt_allowed}"""
        return self.conn.call("/device/lock_state", retries=2)

    def list_apps(self) -> list[dict[str, str]]:
        return self.conn.call("/app/list", retries=2)["apps"]

    # Actions: never retried automatically.
    def tap(self, x: int, y: int, duration_ms: int | None = None) -> None:
        payload: dict[str, Any] = {"x": x, "y": y}
        if duration_ms is not None:
            payload["duration_ms"] = duration_ms
        self.conn.call("/input/tap", payload)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 400) -> None:
        self.conn.call(
            "/input/swipe",
            {"from": {"x": x1, "y": y1}, "to": {"x": x2, "y": y2}, "duration_ms": duration_ms},
        )

    def back(self) -> None:
        self.conn.call("/input/back")

    def home(self) -> None:
        self.conn.call("/input/home")

    def double_tap(self, x: int, y: int) -> None:
        self.conn.call("/input/double_tap", {"x": x, "y": y})

    def lock(self) -> None:
        """Turn the screen off and lock the phone (Android 9+)."""
        self.conn.call("/device/lock")

    def type_text(self, text: str, submit: bool = False) -> None:
        self.conn.call("/input/text", {"text": text, "submit": submit})

    def unlock(self, target: str = "lock_screen") -> dict[str, Any]:
        """Draw the pattern saved on the phone, either on the lock screen or on the unlock
        prompt of an app the user allow-listed on the phone (target="app_prompt"). One attempt;
        the phone pauses replay after a failure. Callers must get the user's approval first."""
        return self.conn.call("/device/unlock", {"target": target}, timeout=30.0)

    def launch_app(self, package: str) -> None:
        self.conn.call("/app/launch", {"package": package})
