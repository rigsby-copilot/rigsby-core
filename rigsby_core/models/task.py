"""Task lifecycle and execution history."""

from __future__ import annotations

import enum
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from rigsby_core.models.action import Action


class TaskStatus(str, enum.Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STEP_LIMIT = "step_limit_reached"


@dataclass
class StepResult:
    ok: bool
    message: str


@dataclass
class Step:
    index: int
    screen_summary: str
    progress: str
    action: Action
    sensitive: bool
    result: StepResult | None = None
    foreground_package: str | None = None
    started_at: float = field(default_factory=time.time)

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["action"] = {"type": self.action.type, **self.action.params}
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Step":
        params = dict(data.get("action") or {})
        result = data.get("result")
        return cls(
            index=data["index"],
            screen_summary=data.get("screen_summary", ""),
            progress=data.get("progress", ""),
            action=Action(params.pop("type", "unknown"), params),
            sensitive=bool(data.get("sensitive")),
            result=StepResult(bool(result["ok"]), result.get("message", "")) if result else None,
            foreground_package=data.get("foreground_package"),
            started_at=data.get("started_at") or time.time(),
        )


@dataclass
class Task:
    objective: str
    max_steps: int
    status: TaskStatus = TaskStatus.RUNNING
    steps: list[Step] = field(default_factory=list)
    # Free-form facts gathered outside of steps (user answers, failed decisions).
    notes: list[str] = field(default_factory=list)
    summary: str | None = None
    # Text the user had selected on the laptop when they gave the objective, if any.
    selected_text: str | None = None
    # Where the objective came from: "cli", "voice", "portal" or "trigger".
    source: str = "cli"
    # The memory notes in effect when the run started (re-read before every decision).
    memory: str = ""
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def finish(self, status: TaskStatus, summary: str) -> None:
        self.status = status
        self.summary = summary
        self.finished_at = time.time()

    def to_json(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "status": self.status.value,
            "summary": self.summary,
            "max_steps": self.max_steps,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "notes": self.notes,
            "selected_text": self.selected_text,
            "source": self.source,
            "memory": self.memory,
            "steps": [s.to_json() for s in self.steps],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Task":
        return cls(
            objective=data.get("objective", ""),
            max_steps=data.get("max_steps", 0),
            status=TaskStatus(data.get("status", TaskStatus.FAILED.value)),
            steps=[Step.from_json(s) for s in data.get("steps") or []],
            notes=list(data.get("notes") or []),
            summary=data.get("summary"),
            selected_text=data.get("selected_text"),
            source=data.get("source", "cli"),
            memory=data.get("memory", ""),
            started_at=data.get("started_at") or time.time(),
            finished_at=data.get("finished_at"),
        )


def recap(task: Task, last_steps: int = 6) -> str:
    """A short account of a finished run, given to the next run so "that was wrong" makes sense."""
    lines = [f'objective "{task.objective}" -> {task.status.value}: {task.summary or ""}']
    for step in task.steps[-last_steps:]:
        outcome = "" if step.result is None else (" (ok)" if step.result.ok else " (failed)")
        lines.append(f"{step.index}. {step.action.describe()}{outcome}")
    return " | ".join(lines)
