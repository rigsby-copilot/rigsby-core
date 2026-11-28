"""A Claude Code job: a prompt the server hands to a laptop that has Claude Code, to run there.

Jobs are created from a laptop (`rigsby job`) or the phone (Rigsby Operator), kept by the server
(server/rigsby_server/jobs.py) and run by a laptop that opted in (client/rigsby_client/agents.py).

    queued ──(due, a capable laptop is online)──► assigned ──(laptop starts claude)──► running
       │                                             │                                  │
       └──────────────── cancelled ◄─────────────────┴──────────────────────────────────┤
                                                                                         ▼
                                                                    done | failed | interrupted
"""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

QUEUED, ASSIGNED, RUNNING = "queued", "assigned", "running"
DONE, FAILED, CANCELLED, INTERRUPTED = "done", "failed", "cancelled", "interrupted"
ACTIVE = (QUEUED, ASSIGNED, RUNNING)
FINISHED = (DONE, FAILED, CANCELLED, INTERRUPTED)
STATUSES = ACTIVE + FINISHED

MAX_PROMPT = 20_000
MAX_RESULT = 20_000   # the end of Claude's final answer, kept with the job
MAX_PROGRESS = 300    # the latest line of progress


@dataclass
class Job:
    id: str
    prompt: str
    laptop: str = ""           # key_id of the laptop it must run on; "" = any laptop with Claude Code
    folder: str = ""           # one of that laptop's allowed folders; "" = its default folder
    run_at: float = 0.0        # not before this time (0 = as soon as possible)
    created_at: float = 0.0
    created_by: str = ""       # "laptop <name>" or "phone"
    status: str = QUEUED
    assigned_to: str = ""      # key_id of the laptop running it
    assigned_name: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    progress: str = ""         # the latest thing Claude said or did
    result: str = ""           # Claude's final answer (truncated to MAX_RESULT)
    error: str = ""
    cost_usd: float = 0.0
    turns: int = 0
    attempts: int = 0          # times it was handed to a laptop
    extra: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def new(prompt: str, *, laptop: str = "", folder: str = "", run_at: float = 0.0, created_by: str = "") -> "Job":
        return Job(id=uuid.uuid4().hex[:8], prompt=prompt, laptop=laptop, folder=folder, run_at=float(run_at or 0),
                   created_at=time.time(), created_by=created_by)

    @property
    def active(self) -> bool:
        return self.status in ACTIVE

    def due(self, now: float | None = None) -> bool:
        return self.status == QUEUED and self.run_at <= (time.time() if now is None else now)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_json(data: dict[str, Any]) -> "Job":
        known = {k: data[k] for k in Job.__dataclass_fields__ if k in data}
        job = Job(**known)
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
