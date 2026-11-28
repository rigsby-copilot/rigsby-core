"""Finding installed apps on the phone by name (used by the agent's find_app and `rigsby phone apps`)."""

from __future__ import annotations

import difflib

from .phone import Phone


class AppCatalog:
    """Resolves app names to packages using the phone's launcher list (fetched lazily)."""

    def __init__(self, phone: Phone):
        self.phone = phone
        self._apps: list[dict[str, str]] | None = None

    @property
    def apps(self) -> list[dict[str, str]]:
        if self._apps is None:
            self._apps = self.phone.list_apps()
        return self._apps

    def search(self, query: str | None, limit: int = 15) -> str:
        """Human/model-readable list of installed apps matching the query (all apps if empty)."""
        apps = self.apps
        if not query:
            listing = "; ".join(f"{a['label']} ({a['package']})" for a in apps[:400])
            return f"{len(apps)} installed apps: {listing}"
        q = query.strip().lower()
        words = q.split()
        matches = [
            a for a in apps
            if q in a["label"].lower() or q in a["package"].lower()
            or all(w in f"{a['label']} {a['package']}".lower() for w in words)
        ]
        if not matches:
            labels = {a["label"].lower(): a for a in apps}
            matches = [labels[c] for c in difflib.get_close_matches(q, list(labels), n=5, cutoff=0.5)]
        if not matches:
            return f"No installed app matches '{query}'. Call find_app with no query to list all apps."
        listing = "; ".join(f"{a['label']} ({a['package']})" for a in matches[:limit])
        more = f" (+{len(matches) - limit} more)" if len(matches) > limit else ""
        return f"Apps matching '{query}': {listing}{more}"

    def resolve(self, query: str) -> tuple[str | None, str]:
        """Returns (package, message). package is None when the name is unknown or ambiguous."""
        q = query.strip().lower()
        apps = self.apps
        for app in apps:
            if app["package"].lower() == q:
                return app["package"], app["label"]
        exact = [a for a in apps if a["label"].lower() == q]
        if len(exact) == 1:
            return exact[0]["package"], exact[0]["label"]
        partial = exact or [a for a in apps if q in a["label"].lower() or q in a["package"].lower()]
        if len(partial) == 1:
            return partial[0]["package"], partial[0]["label"]
        if len(partial) > 1:
            names = ", ".join(f"{a['label']} ({a['package']})" for a in partial[:8])
            return None, f"'{query}' matches several apps: {names}. Use the exact package or ask the user."
        labels = {a["label"].lower(): a for a in apps}
        close = difflib.get_close_matches(q, list(labels), n=5, cutoff=0.6)
        if len(close) == 1:
            app = labels[close[0]]
            return app["package"], app["label"]
        if close:
            names = ", ".join(f"{labels[c]['label']} ({labels[c]['package']})" for c in close)
            return None, f"No app named '{query}'. Similar: {names}."
        return None, f"No installed app matches '{query}'."
