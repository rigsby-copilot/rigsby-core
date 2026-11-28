"""What the laptop knows about the phone's screen at one moment."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

# Claude downsizes large images anyway; sending at most ~1.15 MP keeps coordinates exact.
MAX_LONG_EDGE = 1568
MAX_PIXELS = 1_150_000


@dataclass
class DeviceInfo:
    manufacturer: str
    model: str
    android_version: str
    sdk_int: int
    width: int
    height: int
    density_dpi: int
    rotation: int
    accessibility_connected: bool
    screenshot_supported: bool
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "DeviceInfo":
        screen = data.get("screen", {})
        return cls(
            manufacturer=data.get("manufacturer", "?"),
            model=data.get("model", "?"),
            android_version=data.get("android_version", "?"),
            sdk_int=int(data.get("sdk_int", 0)),
            width=int(screen.get("width", 0)),
            height=int(screen.get("height", 0)),
            density_dpi=int(screen.get("density_dpi", 0)),
            rotation=int(screen.get("rotation", 0)),
            accessibility_connected=bool(data.get("accessibility_connected")),
            screenshot_supported=bool(data.get("screenshot_supported")),
            raw=data,
        )


@dataclass
class Screenshot:
    png: bytes
    width: int
    height: int
    timestamp_ms: int


@dataclass
class UiElement:
    index: int
    cls: str
    bounds: tuple[int, int, int, int]  # left, top, right, bottom in device pixels
    text: str | None = None
    desc: str | None = None
    hint: str | None = None
    resource_id: str | None = None
    clickable: bool = False
    editable: bool = False
    scrollable: bool = False
    checked: bool | None = None
    focused: bool = False
    selected: bool = False
    password: bool = False
    enabled: bool = True

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "UiElement":
        left, top, right, bottom = (int(v) for v in d["bounds"])
        return cls(
            index=int(d["index"]),
            cls=d.get("class", "View"),
            bounds=(left, top, right, bottom),
            text=d.get("text"),
            desc=d.get("desc"),
            hint=d.get("hint"),
            resource_id=d.get("resource_id"),
            clickable=bool(d.get("clickable") or d.get("long_clickable")),
            editable=bool(d.get("editable")),
            scrollable=bool(d.get("scrollable")),
            checked=d.get("checked"),
            focused=bool(d.get("focused")),
            selected=bool(d.get("selected")),
            password=bool(d.get("password")),
            enabled=d.get("enabled", True),
        )

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.bounds
        return (left + right) // 2, (top + bottom) // 2

    @property
    def label(self) -> str:
        return " / ".join(s for s in (self.text, self.desc, self.hint) if s) or ""

    def contains(self, x: int, y: int) -> bool:
        left, top, right, bottom = self.bounds
        return left <= x < right and top <= y < bottom

    @property
    def area(self) -> int:
        left, top, right, bottom = self.bounds
        return max(0, right - left) * max(0, bottom - top)


@dataclass
class UiTree:
    package: str | None
    elements: list[UiElement]
    truncated: bool = False

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "UiTree":
        return cls(
            package=data.get("package"),
            elements=[UiElement.from_json(n) for n in data.get("nodes", [])],
            truncated=bool(data.get("truncated")),
        )

    def get(self, index: int) -> UiElement | None:
        for element in self.elements:
            if element.index == index:
                return element
        return None

    def element_at(self, x: int, y: int) -> UiElement | None:
        """The smallest element containing the point, preferring ones with a label."""
        hits = [e for e in self.elements if e.contains(x, y)]
        if not hits:
            return None
        labelled = [e for e in hits if e.label]
        return min(labelled or hits, key=lambda e: e.area)

    def focused_input(self) -> UiElement | None:
        return next((e for e in self.elements if e.editable and e.focused), None)


@dataclass
class Observation:
    """One look at the phone. Coordinates shown to the model are in *image* space; `scale`
    converts them back to device pixels."""

    device_width: int
    device_height: int
    image_png: bytes | None  # resized screenshot sent to the model, None if unavailable
    image_width: int
    image_height: int
    tree: UiTree | None
    screenshot_error: str | None = None
    tree_error: str | None = None

    @property
    def scale(self) -> float:
        return self.device_width / self.image_width if self.image_width else 1.0

    def to_device(self, x: int | float, y: int | float) -> tuple[int, int]:
        dx = int(round(x * self.scale))
        dy = int(round(y * self.scale))
        return min(max(dx, 0), self.device_width - 1), min(max(dy, 0), self.device_height - 1)

    def to_image(self, x: int, y: int) -> tuple[int, int]:
        return int(round(x / self.scale)), int(round(y / self.scale))


def fit_dimensions(width: int, height: int) -> tuple[int, int]:
    factor = min(1.0, MAX_LONG_EDGE / max(width, height), math.sqrt(MAX_PIXELS / (width * height)))
    return max(1, int(width * factor)), max(1, int(height * factor))


def resize_for_model(png: bytes) -> tuple[bytes, int, int]:
    image = Image.open(io.BytesIO(png))
    target = fit_dimensions(image.width, image.height)
    if target != (image.width, image.height):
        image = image.resize(target, Image.LANCZOS)
    out = io.BytesIO()
    image.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue(), image.width, image.height
