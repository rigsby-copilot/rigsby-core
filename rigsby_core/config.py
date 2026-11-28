"""Local configuration and run-log locations.

Everything lives under ~/.config/rigsby (and ~/.local/share/rigsby/runs). Set RIGSBY_HOME to keep
everything under one directory instead, e.g. to run a test server and client side by side.

On the server: server/devices.json (paired phone and laptops), connector setups, memory, run logs.
On a laptop: server.json (the server URL and this laptop's key), overlay and trigger settings.
"""

from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    if home := os.environ.get("RIGSBY_HOME"):
        return Path(home) / "config"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "rigsby"


def runs_dir() -> Path:
    if home := os.environ.get("RIGSBY_HOME"):
        return Path(home) / "runs"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "rigsby" / "runs"
