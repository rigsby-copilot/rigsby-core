"""Rigsby's memory as text: a Markdown file of "- " notes (pure functions, no storage).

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


def notes(text: str) -> list[str]:
    return [line[2:].strip() for line in text.splitlines() if line.startswith("- ") and line[2:].strip()]


def with_note(text: str, note: str) -> str:
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f"- {clean_note(note)}\n"


def without_note(text: str, number: int) -> tuple[str, str]:
    """Removes note `number` (1-based, as `notes()` lists them): (new text, removed note)."""
    lines = text.splitlines()
    bullets = [i for i, line in enumerate(lines) if line.startswith("- ") and line[2:].strip()]
    if not 1 <= number <= len(bullets):
        raise IndexError(f"there is no note {number}")
    removed = lines.pop(bullets[number - 1])[2:].strip()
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
