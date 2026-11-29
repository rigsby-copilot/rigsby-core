"""What a profile's Slack, GitHub and Atlas keys must look like, checked the same on the laptop (where
they are kept) and on the server (which only borrows them for a run).

    slack   {"webhooks": {name: "https://hooks.slack.com/..."}, "signoff": "..."}
    github  {"token": "...", "default_repo": "owner/name"}
    atlas   {"url": "https://...", "token": "..."}
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

SLACK_WEBHOOK = re.compile(r"^https://hooks\.slack\.com/(services|workflows|triggers)/[A-Za-z0-9/_-]{10,200}$")
SLACK_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
MAX_WEBHOOKS = 50
MAX_TOKEN = 500


def slack_name(name: Any) -> str:
    """A webhook's name as the user and the agent call it: "#Team chat" -> "team-chat"."""
    return str(name or "").strip().lstrip("#").strip().lower().replace(" ", "-")


def valid_slack_name(name: str) -> bool:
    return bool(SLACK_NAME.match(name))


def valid_slack_webhook(url: Any) -> bool:
    return isinstance(url, str) and bool(SLACK_WEBHOOK.match(url.strip()))


def valid_token(token: Any) -> bool:
    return isinstance(token, str) and 0 < len(token.strip()) <= MAX_TOKEN and not any(c.isspace() for c in token.strip())


def valid_atlas_url(url: Any) -> bool:
    """https on a named, public host: never localhost, a bare IP address or a .local/.internal name, so
    a profile can't point the server at something on the server's own network."""
    try:
        parsed = urlparse(str(url or "").strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    if parsed.scheme != "https" or not host or "." not in host or parsed.username or parsed.password:
        return False
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".arpa")):
        return False
    try:
        ipaddress.ip_address(host.strip("[]"))
        return False
    except ValueError:
        return True
