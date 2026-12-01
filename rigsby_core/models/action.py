"""Actions the reasoning engine may request, and their validation.

Coordinates in an Action are in the screenshot (image) space shown to the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


class ActionValidationError(ValueError):
    pass


SCROLL_DIRECTIONS = ("up", "down", "left", "right")

# type -> (required fields, optional fields)
ACTION_FIELDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "tap": (("x", "y"), ()),
    "long_press": (("x", "y"), ()),
    "tap_element": (("element",), ()),
    "double_tap": ((), ("element", "x", "y")),
    "lock_phone": ((), ()),
    "swipe": (("x", "y", "x2", "y2"), ("duration_ms",)),
    "scroll": (("direction",), ("element",)),
    "type_text": (("text",), ("submit",)),
    "back": ((), ()),
    "home": ((), ()),
    "launch_app": (("app",), ()),
    "find_app": ((), ("query",)),
    "wait": ((), ("seconds",)),
    "ask_user": (("question",), ()),
    "wait_for_user": (("reason",), ()),
    "remember": (("note",), ()),
    "slack_lookup": (("query",), ()),
    "slack_send": (("to", "text"), ("to_name",)),
    "room_message": (("room", "text"), ("to",)),
    "room_request": (("room", "to", "text"), ()),
    "github_repos": ((), ("query",)),
    "github_workflows": (("repo",), ()),
    "github_runs": (("repo",), ("workflow",)),
    "github_run_workflow": (("repo", "workflow"), ("ref", "inputs")),
    "atlas_stats": ((), ()),
    "atlas_area": (("lat", "lon"), ("radius_m",)),
    "atlas_roads_near": (("lat", "lon"), ()),
    "atlas_routes": ((), ()),
    "atlas_plan": (("lat", "lon"), ("origin_lat", "origin_lon")),
    "atlas_navigate": (("mode",), ("route_id", "lat", "lon")),
    "atlas_navigation_stop": ((), ()),
    "claude_code_job": (("prompt", "folder"), ("laptop", "when", "past")),
    "claude_code_jobs": ((), ()),
    "claude_code_history": ((), ("query", "job_id", "past")),
    "claude_code_cancel": (("job_id",), ()),
    "done": (("summary",), ()),
    "fail": (("summary",), ()),
}

TERMINAL_ACTIONS = {"done", "fail"}
PHONE_ACTIONS = {"tap", "long_press", "tap_element", "double_tap", "swipe", "scroll", "type_text", "back", "home",
                 "launch_app", "lock_phone"}
SLACK_ACTIONS = {"slack_lookup", "slack_send"}
GITHUB_ACTIONS = {"github_repos", "github_workflows", "github_runs", "github_run_workflow"}
ATLAS_ACTIONS = {"atlas_stats", "atlas_area", "atlas_roads_near", "atlas_routes", "atlas_plan", "atlas_navigate",
                "atlas_navigation_stop"}
# Claude Code jobs on the user's laptops (rigsby_core/models/job.py): no phone needed.
JOB_ACTIONS = {"claude_code_job", "claude_code_jobs", "claude_code_history", "claude_code_cancel"}
# Messages to the people in a room (client/rigsby_client/rooms.py), through the user's laptop: no phone needed.
ROOM_ACTIONS = {"room_message", "room_request"}
MAX_ROOM_MESSAGE = 2000
ATLAS_MODES = ("familiar", "balanced", "exploration", "normal")
_ROUTE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# These become arguments of a `gh` command, so nothing may look like a flag or a path trick.
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.][A-Za-z0-9_.-]*$")
_WORKFLOW = re.compile(r"^[A-Za-z0-9_.][A-Za-z0-9 _.()/-]{0,99}$")  # a name like "Deploy (prod)" or a file
_REF = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,199}$")
_INPUT_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,99}$")
# Actions that need the phone (a phone-free run connects to it when the model picks one).
NEEDS_PHONE = PHONE_ACTIONS | {"find_app", "wait", "wait_for_user"}


@dataclass
class Action:
    type: str
    params: dict[str, Any] = field(default_factory=dict)

    def __getitem__(self, key: str) -> Any:
        return self.params[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)

    def describe(self) -> str:
        p = self.params
        match self.type:
            case "tap" | "long_press":
                return f"{self.type} ({p['x']}, {p['y']})"
            case "tap_element":
                return f"tap_element [{p['element']}]"
            case "double_tap":
                return f"double_tap [{p['element']}]" if "element" in p else f"double_tap ({p['x']}, {p['y']})"
            case "lock_phone":
                return "lock_phone"
            case "swipe":
                return f"swipe ({p['x']}, {p['y']}) -> ({p['x2']}, {p['y2']})"
            case "scroll":
                where = f" in [{p['element']}]" if "element" in p else ""
                return f"scroll {p['direction']}{where}"
            case "type_text":
                return f"type {p['text']!r}" + (" + submit" if p.get("submit") else "")
            case "launch_app":
                return f"launch_app {p['app']!r}"
            case "find_app":
                return f"find_app {p['query']!r}" if p.get("query") else "find_app (all apps)"
            case "wait":
                return f"wait {p.get('seconds', 1.5)}s"
            case "ask_user":
                return f"ask_user {p['question']!r}"
            case "wait_for_user":
                return f"wait_for_user {p['reason']!r}"
            case "remember":
                return f"remember {p['note']!r}"
            case "slack_lookup":
                return f"slack_lookup {p['query']!r}"
            case "slack_send":
                who = f"{p['to_name']} ({p['to']})" if p.get("to_name") else p["to"]
                return f"slack_send to {who}: {p['text']!r}"
            case "room_message":
                return f"room_message in {p['room']} to {p.get('to') or 'everyone'}: {p['text']!r}"
            case "room_request":
                return f"room_request in {p['room']} to {p['to']}'s Rigsby: {p['text']!r}"
            case "github_repos":
                return f"github_repos {p['query']!r}" if p.get("query") else "github_repos"
            case "github_workflows":
                return f"github_workflows {p['repo']}"
            case "github_runs":
                return f"github_runs {p['repo']}" + (f" {p['workflow']!r}" if p.get("workflow") else "")
            case "github_run_workflow":
                extra = f" on {p['ref']}" if p.get("ref") else ""
                if p.get("inputs"):
                    extra += " with " + ", ".join(f"{k}={v}" for k, v in p["inputs"].items())
                return f"github_run_workflow {p['workflow']!r} in {p['repo']}{extra}"
            case "atlas_area" | "atlas_roads_near" | "atlas_plan":
                return f"{self.type} ({p['lat']:.5f}, {p['lon']:.5f})"
            case "atlas_navigate":
                target = f"route {p['route_id']}" if p.get("route_id") else (
                    f"({p['lat']:.5f}, {p['lon']:.5f})" if "lat" in p else "")
                return f"atlas_navigate {p['mode']} {target}".strip()
            case "claude_code_job":
                where = f" on {p['laptop']}" if p.get("laptop") else ""
                when = str(p.get("when") or "")
                when = (f" {when}" if when.lower().startswith(("every", "each")) else f" at {when}") if when else ""
                when += f" (given the jobs of the last {p['past']})" if p.get("past") else ""
                prompt = " ".join(str(p["prompt"]).split())
                return f"claude_code_job in {p['folder']}{where}{when}: {prompt[:80] + ('…' if len(prompt) > 80 else '')!r}"
            case "claude_code_history":
                about = " ".join(f"{k}={p[k]!r}" for k in ("job_id", "query", "past") if p.get(k))
                return f"claude_code_history {about}".strip()
            case "claude_code_cancel":
                return f"claude_code_cancel {p['job_id']}"
            case "done" | "fail":
                return f"{self.type}: {p['summary']}"
            case _:
                return self.type


def parse_action(raw: dict[str, Any]) -> Action:
    """Validate a model-produced action dict. Unknown or irrelevant fields are dropped."""
    if not isinstance(raw, dict):
        raise ActionValidationError("action must be an object")
    action_type = raw.get("type")
    if action_type not in ACTION_FIELDS:
        raise ActionValidationError(f"unknown action type {action_type!r}")
    required, optional = ACTION_FIELDS[action_type]
    params: dict[str, Any] = {}
    for name in required:
        if raw.get(name) is None:
            raise ActionValidationError(f"{action_type} requires '{name}'")
        params[name] = raw[name]
    for name in optional:
        if raw.get(name) is not None:
            params[name] = raw[name]

    for name in ("x", "y", "x2", "y2", "element", "duration_ms"):
        if name in params:
            try:
                params[name] = int(params[name])
            except (TypeError, ValueError):
                raise ActionValidationError(f"'{name}' must be an integer") from None
            if params[name] < 0:
                raise ActionValidationError(f"'{name}' must not be negative")
    if action_type == "double_tap" and "element" not in params and not ("x" in params and "y" in params):
        raise ActionValidationError("double_tap needs an element, or x and y")
    if action_type == "double_tap" and "element" in params:
        params.pop("x", None)
        params.pop("y", None)
    if "duration_ms" in params and not 1 <= params["duration_ms"] <= 10_000:
        raise ActionValidationError("duration_ms must be between 1 and 10000")
    if action_type == "scroll" and params["direction"] not in SCROLL_DIRECTIONS:
        raise ActionValidationError(f"scroll direction must be one of {SCROLL_DIRECTIONS}")
    if action_type == "wait":
        seconds = float(params.get("seconds", 1.5))
        if not 0 < seconds <= 30:
            raise ActionValidationError("wait seconds must be in (0, 30]")
        params["seconds"] = seconds
    if action_type == "type_text":
        params["text"] = str(params["text"])
        params["submit"] = bool(params.get("submit", False))
    if "query" in params:
        params["query"] = str(params["query"]).strip()
    if action_type == "slack_lookup" and not params["query"]:
        raise ActionValidationError("slack_lookup needs a query")
    if action_type == "slack_send":
        params["text"] = str(params["text"])
        if not params["text"].strip():
            raise ActionValidationError("slack_send needs text")
    if action_type in ("room_message", "room_request"):
        params["text"] = str(params["text"]).strip()
        if not params["text"]:
            raise ActionValidationError(f"{action_type} needs text")
        if len(params["text"]) > MAX_ROOM_MESSAGE:
            raise ActionValidationError(f"{action_type} text is at most {MAX_ROOM_MESSAGE} characters")
        params["room"] = str(params["room"]).strip().lower()
        if not re.match(r"^[a-z0-9][a-z0-9-]{2,39}$", params["room"]):
            raise ActionValidationError("room must be a room ID from the rooms you are in")
        if action_type == "room_message" and "to" in params and str(params["to"]).strip().lower() in ("", "everyone", "all"):
            params.pop("to")
        if action_type == "room_request" and (str(params["to"]).strip().lower() in ("", "everyone", "all") or "," in str(params["to"])):
            raise ActionValidationError("room_request is for one member: their name or email")
    if action_type in GITHUB_ACTIONS:
        _validate_github(params)
    if action_type in ATLAS_ACTIONS:
        _validate_atlas(action_type, params)
    if action_type == "claude_code_job":
        params["prompt"] = str(params["prompt"]).strip()
        if not params["prompt"]:
            raise ActionValidationError("claude_code_job needs a prompt")
        if len(params["prompt"]) > 20_000:
            raise ActionValidationError("claude_code_job's prompt is too long (at most 20,000 characters)")
        params["folder"] = str(params["folder"]).strip()
        if not params["folder"].startswith(("/", "~")):
            raise ActionValidationError("claude_code_job's folder must be a full path (/… or ~/…), from the user's notes")
        for name in ("laptop", "when", "past"):
            if name in params:
                params[name] = str(params[name]).strip()
                if not params[name]:
                    params.pop(name)
    for name in ("app", "question", "summary", "reason", "note", "to", "to_name", "job_id"):
        if name in params:
            params[name] = str(params[name]).strip()
            if not params[name]:
                raise ActionValidationError(f"'{name}' must not be empty")
    return Action(action_type, params)


def _validate_github(params: dict[str, Any]) -> None:
    for name, pattern, example in (("repo", _REPO, "owner/name"), ("workflow", _WORKFLOW, "deploy.yml"),
                                   ("ref", _REF, "main")):
        if name not in params:
            continue
        value = str(params[name]).strip()
        if ".." in value or not pattern.match(value):
            raise ActionValidationError(f"'{name}' must look like {example!r}, got {value!r}")
        params[name] = value
    if "inputs" in params:
        inputs = params["inputs"]
        if not isinstance(inputs, dict):
            raise ActionValidationError("'inputs' must be an object of name -> value")
        clean = {}
        for key, value in inputs.items():
            if not _INPUT_KEY.match(str(key)):
                raise ActionValidationError(f"workflow input name {key!r} is not valid")
            if isinstance(value, bool):
                value = "true" if value else "false"
            if not isinstance(value, (str, int, float)):
                raise ActionValidationError(f"workflow input {key!r} must be a string")
            clean[str(key)] = str(value)
        params["inputs"] = clean


def _validate_atlas(action_type: str, params: dict[str, Any]) -> None:
    for lat_name, lon_name in (("lat", "lon"), ("origin_lat", "origin_lon")):
        if (lat_name in params) != (lon_name in params):
            raise ActionValidationError(f"give both '{lat_name}' and '{lon_name}', or neither")
        for name, limit in ((lat_name, 90.0), (lon_name, 180.0)):
            if name in params:
                try:
                    params[name] = float(params[name])
                except (TypeError, ValueError):
                    raise ActionValidationError(f"'{name}' must be a number") from None
                if not -limit <= params[name] <= limit:
                    raise ActionValidationError(f"'{name}' is out of range")
    if "radius_m" in params:
        try:
            params["radius_m"] = float(params["radius_m"])
        except (TypeError, ValueError):
            raise ActionValidationError("'radius_m' must be a number") from None
        if not 50 <= params["radius_m"] <= 20_000:
            raise ActionValidationError("'radius_m' must be between 50 and 20000")
    if action_type == "atlas_navigate":
        params["mode"] = str(params["mode"]).strip().lower()
        if params["mode"] not in ATLAS_MODES:
            raise ActionValidationError(f"mode must be one of {ATLAS_MODES}")
        if "route_id" in params:
            params["route_id"] = str(params["route_id"]).strip()
            if not _ROUTE_ID.match(params["route_id"]):
                raise ActionValidationError("'route_id' must be an id from atlas_routes")
        if "route_id" not in params and "lat" not in params:
            raise ActionValidationError("atlas_navigate needs a route_id or a destination (lat, lon)")
