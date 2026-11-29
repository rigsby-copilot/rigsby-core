"""A Claude Code job: a prompt that runs with Claude Code on one of your laptops.

The laptop owns the job. A job is created on a laptop (`rigsby job`) or on the phone; the server picks
a connected laptop that has Claude Code and hands the job over at once, and stores nothing. That laptop
keeps it (client/rigsby_client/jobs.py), waits until it is due, runs `claude -p` in an allowed folder
and reports each change back through the server, which passes it on to your other devices.

    queued ──(due, nothing else running)──► running ──► done | failed | cancelled
       └─────────────────────► cancelled          └──(laptop restarted mid-run)──► interrupted
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

QUEUED, RUNNING = "queued", "running"
DONE, FAILED, CANCELLED, INTERRUPTED = "done", "failed", "cancelled", "interrupted"
ACTIVE = (QUEUED, RUNNING)
FINISHED = (DONE, FAILED, CANCELLED, INTERRUPTED)
STATUSES = ACTIVE + FINISHED

MAX_PROMPT = 20_000
MAX_RESULT = 20_000   # the end of Claude's final answer, kept with the job
MAX_PROGRESS = 300    # the latest line of progress


@dataclass
class Job:
    id: str
    prompt: str
    folder: str = ""           # where it runs: one of the laptop's allowed folders
    run_at: float = 0.0        # not before this time (0 = as soon as possible)
    created_at: float = 0.0
    created_by: str = ""       # the device it came from, e.g. "office mac" or "phone"
    status: str = QUEUED
    laptop: str = ""           # key_id of the laptop that holds it
    laptop_name: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    progress: str = ""         # the latest thing Claude said or did
    result: str = ""           # Claude's final answer (its end, at most MAX_RESULT)
    error: str = ""
    cost_usd: float = 0.0
    turns: int = 0
    updated_at: float = 0.0    # the last change; the newest copy wins when devices' lists are merged

    @staticmethod
    def new(prompt: str, *, folder: str = "", run_at: float = 0.0, created_by: str = "") -> "Job":
        now = time.time()
        return Job(id=uuid.uuid4().hex[:8], prompt=prompt, folder=folder, run_at=float(run_at or 0),
                   created_at=now, created_by=created_by, updated_at=now)

    @property
    def active(self) -> bool:
        return self.status in ACTIVE

    def due(self, now: float | None = None) -> bool:
        return self.status == QUEUED and self.run_at <= (time.time() if now is None else now)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_json(data: dict[str, Any]) -> "Job":
        job = Job(**{k: data[k] for k in Job.__dataclass_fields__ if k in data})
        if job.status not in STATUSES:
            job.status = FAILED
        return job


def summary(job: dict[str, Any] | Job, width: int = 60) -> str:
    """One line for lists: the prompt, squashed."""
    prompt = job.prompt if isinstance(job, Job) else str(job.get("prompt", ""))
    line = " ".join(prompt.split())
    return line if len(line) <= width else line[: width - 1] + "…"


def tail(text: str, limit: int) -> str:
    """The end of `text`, at most `limit` characters (Claude's conclusion is at the end)."""
    return text if len(text) <= limit else "…" + text[-(limit - 1):]


def parse_when(text: str, now: datetime | None = None) -> float:
    """When a job should run, as people say it, in this machine's local time -> epoch seconds:
    '18:30' or '9:15 pm' (today, or tomorrow if already past), 'tomorrow 09:00', 'in 2h' / '45m' / 'in 1 day',
    '2026-11-29 09:00', or 'now'. The laptop that runs the job reads it, so times are in the user's time zone."""
    now = now or datetime.now()
    text = " ".join(text.strip().lower().split())
    if text in ("", "now", "asap", "right now", "immediately"):
        return 0.0
    if m := re.fullmatch(r"(?:in\s+)?(\d+)\s*(m|min|mins|minutes?|h|hrs?|hours?|d|days?)", text):
        amount, unit = int(m.group(1)), m.group(2)[0]
        delta = {"m": timedelta(minutes=amount), "h": timedelta(hours=amount), "d": timedelta(days=amount)}[unit]
        return (now + delta).timestamp()
    tomorrow = text.startswith("tomorrow")
    clock = text[len("tomorrow"):].strip().removeprefix("at ").strip() if tomorrow else text.removeprefix("at ").strip()
    if m := re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", clock or ("9:00" if tomorrow else "")):
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        if m.group(2) is None and m.group(3) is None and not tomorrow:
            raise ValueError(f"Can't read the time {text!r}: try 18:30, 'in 2h' or '2026-11-29 09:00'")
        if m.group(3) == "pm" and hour < 12:
            hour += 12
        elif m.group(3) == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            raise ValueError(f"Can't read the time {text!r}")
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if tomorrow:
            at += timedelta(days=1)
        elif at <= now:
            at += timedelta(days=1)
        return at.timestamp()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dt%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    raise ValueError(f"Can't read the time {text!r}: try 18:30, 'in 2h', 'tomorrow 9:00' or '2026-11-29 09:00'")
