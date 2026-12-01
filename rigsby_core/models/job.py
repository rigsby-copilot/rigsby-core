"""A Claude Code job: a prompt that runs with Claude Code on one of your laptops.

The laptop owns the job. A job is created on a laptop (`rigsby job`) or on the phone; the server picks
a connected laptop that has Claude Code and hands the job over at once, and stores nothing. That laptop
keeps it (client/rigsby_client/jobs.py), waits until it is due, runs `claude -p` in an allowed folder
and reports each change back through the server, which passes it on to your other devices.

    queued ──(due, nothing else running)──► running ──► done | failed | cancelled
       └─────────────────────► cancelled          └──(laptop restarted mid-run)──► interrupted

A repeating job ("every day 19:00") is a series of jobs: when one ends (however it ends, unless it is
cancelled) the laptop queues the next, counted from now, so runs it was off for don't pile up.
Cancelling any job of a series ends the series.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, time as clock_time, timedelta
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
    repeat: str = ""           # "every day 19:00" (str(Repeat)); "" = runs once
    series: str = ""           # shared by the jobs of one repeating job: the first one's id
    past_hours: float = 0.0    # it is given the jobs that ended in the last so many hours, as of when it starts

    @staticmethod
    def new(prompt: str, *, folder: str = "", run_at: float = 0.0, created_by: str = "", repeat: str = "",
            series: str = "", past_hours: float = 0.0) -> "Job":
        now = time.time()
        job_id = uuid.uuid4().hex[:8]
        return Job(id=job_id, prompt=prompt, folder=folder, run_at=float(run_at or 0),
                   created_at=now, created_by=created_by, updated_at=now, repeat=repeat,
                   series=series or (job_id if repeat else ""), past_hours=past_hours)

    def following(self, now: float | None = None) -> "Job | None":
        """The next job of a repeating one; None if it runs once."""
        repeat = parse_repeat(self.repeat) if self.repeat else None
        if repeat is None:
            return None
        run_at = repeat.next(time.time() if now is None else now, self.run_at)
        return Job.new(self.prompt, folder=self.folder, run_at=run_at, created_by=self.created_by,
                       repeat=self.repeat, series=self.series or self.id, past_hours=self.past_hours)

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


DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MIN_REPEAT = 15   # minutes
_DAY_WORDS = {w: i for i, full in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"))
              for w in (full, full + "s", full[:3])} | {"tues": 1, "weds": 2, "thur": 3, "thurs": 3}
_DAY_SETS = {"day": range(7), "days": range(7), "daily": range(7), "weekday": range(5), "weekdays": range(5),
             "weekend": (5, 6), "weekends": (5, 6)}
_FILLER = {"at", "on", "and", "morning", "afternoon", "evening", "night"}   # the time says when
_REPEATS = re.compile(r"(every|each|daily|hourly|weekly|weekdays|weekends|(mon|tues|wednes|thurs|fri|satur|sun)days)\b")
_INTERVAL = re.compile(r"(?:(\d+)\s*)?(m|mins?|minutes?|h|hrs?|hours?|d|days?)")
_TIME = re.compile(r"(?<![\w:])(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?![\w:])")


@dataclass(frozen=True)
class Repeat:
    """Either days (0 = Monday) and times of day, or every so many minutes."""

    days: tuple[int, ...] = ()
    times: tuple[tuple[int, int], ...] = ()
    minutes: int = 0

    def __str__(self) -> str:
        if self.minutes:
            for size, unit in ((1440, "d"), (60, "h"), (1, "m")):
                if self.minutes % size == 0:
                    return f"every {self.minutes // size}{unit}"
        days = {tuple(range(7)): "day", tuple(range(5)): "weekday", (5, 6): "weekend"}.get(
            self.days) or ", ".join(DAYS[d] for d in self.days)
        return f"every {days} " + ", ".join(f"{h:02d}:{m:02d}" for h, m in self.times)

    def next(self, now: float, previous: float = 0.0) -> float:
        """The first time after `now`, in this machine's local time. An interval counts from `previous`."""
        if self.minutes:
            step = self.minutes * 60
            start = previous if 0 < previous <= now else now
            return start + step * (int((now - start) // step) + 1)
        today = datetime.fromtimestamp(now).date()
        for offset in range(9):
            day = today + timedelta(days=offset)
            if day.weekday() not in self.days:
                continue
            for hour, minute in self.times:
                at = datetime.combine(day, clock_time(hour, minute)).timestamp()
                if at > now:
                    return at
        raise ValueError(f"{self} never comes")


def parse_repeat(text: str) -> Repeat | None:
    """How often a job repeats, as people say it: 'every day 7pm', 'every 7pm', 'every weekday 9:00, 18:30',
    'every mon, thu at 10:00', 'every 2h'. None if the text isn't about repeating (see parse_when)."""
    said = text
    text = " ".join(text.strip().lower().split())
    if not _REPEATS.match(text):
        return None
    help_ = f"Can't read how often {said!r} is: try 'every day 19:00', 'every weekday 9:00, 18:00', 'every mon, thu 10:00' or 'every 2h'"
    body = re.sub(r"^(every|each)\s*", "", text)
    body = "1h" if body == "hourly" else body
    if (m := _INTERVAL.fullmatch(body)) and not (m.group(1) is None and m.group(2)[0] == "d"):
        minutes = int(m.group(1) or 1) * {"m": 1, "h": 60, "d": 1440}[m.group(2)[0]]
        if minutes < MIN_REPEAT:
            raise ValueError(f"A job can repeat every {MIN_REPEAT} minutes at most, not {said!r}")
        return Repeat(minutes=minutes)
    times: set[tuple[int, int]] = set()
    for hour_text, minute_text, half in _TIME.findall(body):
        hour, minute = int(hour_text), int(minute_text or 0)
        if not (minute_text or half) or (half and not 1 <= hour <= 12):
            raise ValueError(help_)
        hour = hour % 12 + (12 if half == "pm" else 0) if half else hour
        if hour > 23 or minute > 59:
            raise ValueError(help_)
        times.add((hour, minute))
    days: set[int] = set()
    weekly = False
    for word in re.findall(r"[^\s,]+", _TIME.sub(" ", body)):
        if word in ("weekly", "week"):
            weekly = True
        elif word in _DAY_SETS:
            days.update(_DAY_SETS[word])
        elif word in _DAY_WORDS:
            days.add(_DAY_WORDS[word])
        elif word not in _FILLER:
            raise ValueError(help_)
    if not times or (weekly and not days):
        raise ValueError(help_)
    return Repeat(days=tuple(sorted(days or range(7))), times=tuple(sorted(times)))


MAX_PAST_HOURS = 90 * 24.0


def parse_past(text: str) -> float:
    """How far back to look, in hours: '24h', '7d', '2 weeks', 'today' (the last 24 hours). '' = not at all (0)."""
    said = text
    text = " ".join(text.strip().lower().split()).removeprefix("last ").removeprefix("past ")
    if not text:
        return 0.0
    text = {"today": "24h", "day": "1d", "yesterday": "2d", "week": "1w", "month": "30d", "all": "90d"}.get(text, text)
    m = re.fullmatch(r"(\d+)\s*(h|hrs?|hours?|d|days?|w|weeks?)", text)
    if m is None or int(m.group(1)) == 0:
        raise ValueError(f"Can't read how far back {said!r} is: try '24h', '7d' or 'all'")
    return min(MAX_PAST_HOURS, int(m.group(1)) * {"h": 1.0, "d": 24.0, "w": 168.0}[m.group(2)[0]])
