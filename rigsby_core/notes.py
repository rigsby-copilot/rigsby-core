"""Rigsby's memory as text: a Markdown file, one note per line (pure functions, no storage).

A note is any non-empty line; a leading "- " or "* " bullet is not part of it. Headings ("# …")
and HTML comments are structure, not notes. Rigsby writes new notes as "- " bullets.

The memory itself lives on the user's devices, in a git repository each (rigsby_client/memory_repo.py);
the server only reads it from a device for a run and never stores it (docs/server.md "Memory").
"""

from __future__ import annotations

MAX_NOTE_CHARS = 500
MAX_PROMPT_CHARS = 8000


def clean_note(note: str) -> str:
    note = " ".join(str(note).split())[:MAX_NOTE_CHARS]
    if not note:
        raise ValueError("empty note")
    return note


def _note(line: str) -> str | None:
    """The note on this line, or None for a blank line, a heading or a comment."""
    text = line.strip()
    if not text or text.startswith(("#", "<!--")):
        return None
    if text[:2] in ("- ", "* ") or text in ("-", "*"):
        text = text[2:].strip()
    return text or None


def notes(text: str) -> list[str]:
    return [n for line in text.splitlines() if (n := _note(line))]


def with_note(text: str, note: str) -> str:
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f"- {clean_note(note)}\n"


def without_note(text: str, number: int) -> tuple[str, str]:
    """Removes note `number` (1-based, as `notes()` lists them): (new text, removed note)."""
    lines = text.splitlines()
    found = [i for i, line in enumerate(lines) if _note(line)]
    if not 1 <= number <= len(found):
        raise IndexError(f"there is no note {number}")
    removed = _note(lines.pop(found[number - 1])) or ""
    return normalized("\n".join(lines)), removed


def normalized(text: str) -> str:
    return text if not text or text.endswith("\n") else text + "\n"


def for_prompt(text: str) -> str:
    """The memory as it goes into the agent's prompt ('' if there is none)."""
    text = text.strip()
    if not text:
        return ""
    if len(text) > MAX_PROMPT_CHARS:
        text = text[:MAX_PROMPT_CHARS] + "\n(memory truncated)"
    return text
