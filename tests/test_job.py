"""How often a job repeats, and how far back it looks."""

from datetime import datetime

import pytest

from rigsby_core.models.action import parse_action
from rigsby_core.models.job import Job, parse_past, parse_repeat

NOW = datetime(2026, 12, 1, 20, 0)   # a Tuesday


@pytest.mark.parametrize("said, kept", [
    ("every day 7pm", "every day 19:00"), ("every 7pm", "every day 19:00"), ("daily at 19:00", "every day 19:00"),
    ("Every evening at 7 PM", "every day 19:00"), ("every day 9:00 and 19:00", "every day 09:00, 19:00"),
    ("every weekday 9am, 6:30 pm", "every weekday 09:00, 18:30"), ("weekends at 10:00", "every weekend 10:00"),
    ("every mon, thu 10:00", "every mon, thu 10:00"), ("mondays at 12am", "every mon 00:00"),
    ("weekly on friday 12 pm", "every fri 12:00"), ("every 2h", "every 2h"), ("every 90 minutes", "every 90m"),
    ("hourly", "every 1h"), ("every hour", "every 1h"), ("every 2 days", "every 2d"),
])
def test_how_often(said, kept):
    assert str(parse_repeat(said)) == kept
    assert parse_repeat(kept) == parse_repeat(said)   # what is stored reads back the same


@pytest.mark.parametrize("said", ["18:30", "in 2h", "tomorrow 9:00", "now", "monday 9:00"])
def test_a_single_time_is_not_a_repeat(said):
    assert parse_repeat(said) is None


@pytest.mark.parametrize("said", ["every day", "every day at 7", "every 5m", "every 0h", "every other day 7pm", "weekly 9:00",
                                  "every month 9:00", "every day 25:00", "every day 13pm", "every day 7pm except sunday"])
def test_what_cannot_be_read_is_refused(said):
    with pytest.raises(ValueError):
        parse_repeat(said)


def test_the_next_time():
    def nxt(said, now=NOW, previous=None):
        at = parse_repeat(said).next(now.timestamp(), previous.timestamp() if previous else 0)
        return datetime.fromtimestamp(at)

    assert nxt("every day 7pm") == datetime(2026, 12, 2, 19, 0)
    assert nxt("every day 9:00, 21:00") == datetime(2026, 12, 1, 21, 0)
    assert nxt("every day 20:00") == datetime(2026, 12, 2, 20, 0)      # strictly after now
    assert nxt("every tue 19:00") == datetime(2026, 12, 8, 19, 0)
    assert nxt("every weekday 9:00", datetime(2026, 12, 4, 12, 0)) == datetime(2026, 12, 7, 9, 0)
    assert nxt("every 2h") == datetime(2026, 12, 1, 22, 0)
    assert nxt("every 2h", previous=datetime(2026, 12, 1, 13, 0)) == datetime(2026, 12, 1, 21, 0)  # missed ones are skipped


def test_the_following_job_carries_on_the_series():
    job = Job.new("report", folder="/x", created_by="phone", repeat="every day 19:00", past_hours=24, run_at=1)
    after = job.following(NOW.timestamp())
    assert after.id != job.id and after.series == job.series == job.id
    assert (after.prompt, after.folder, after.created_by, after.repeat, after.past_hours) == \
        ("report", "/x", "phone", "every day 19:00", 24)
    assert Job.new("once").following() is None and Job.new("once").series == ""
    assert Job.from_json({"id": "a", "prompt": "from an older Rigsby"}).repeat == ""


def test_how_far_back():
    assert [parse_past(t) for t in ("", "24h", "today", "last 7 days", "2 weeks", "all", "999d")] == [0, 24, 24, 168, 336, 2160, 2160]
    for bad in ("sometime", "0d"):
        with pytest.raises(ValueError):
            parse_past(bad)


def test_the_actions_say_what_they_do():
    job = parse_action({"type": "claude_code_job", "prompt": "x", "folder": "~/a", "when": "every day 19:00", "past": "24h"})
    assert "every day 19:00 (given the jobs of the last 24h)" in job.describe()
    assert parse_action({"type": "claude_code_history", "query": " login "}).params == {"query": "login"}
