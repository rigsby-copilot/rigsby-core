"""What a profile's Slack, GitHub and Atlas keys must look like, checked the same on the laptop (where
they are kept) and on the server (which only borrows them for a run).

    slack   {"user_token": "xoxp-...", "bot_token": "xoxb-...", "app_token": "xapp-...", "signoff": "..."}
            (the app token never leaves the laptop: it is for Socket Mode there)
    github  {"token": "...", "default_repo": "owner/name"}
    atlas   {"url": "https://...", "token": "..."}
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

SLACK_TOKEN = re.compile(r"^xox[bp]-[A-Za-z0-9-]{10,250}$|^xapp-[A-Za-z0-9-]{10,250}$")
MAX_TOKEN = 500


def valid_slack_token(token: Any, prefix: str) -> bool:
    """A Slack token of one kind: "xoxb-" (bot), "xoxp-" (user) or "xapp-" (app, for Socket Mode)."""
    return isinstance(token, str) and token.strip().startswith(prefix) and bool(SLACK_TOKEN.match(token.strip()))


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
