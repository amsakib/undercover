"""One turn of a conversation: its steps, the time it takes, how it ends, and a turn
that has worked for too long."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from backend.db import engine
from backend.tables import turn_steps, turns
from backend.tests.copilot import (
    SPENT,
    Copilot,
    answer,
    as_dana,
    ask,
    finish,
    paused,
    started,
    step,
    turns_of,
)


@pytest.fixture(autouse=True)
def copilot(monkeypatch):
    return Copilot(monkeypatch)


@pytest.fixture
def dana():
    return as_dana()


def ago(**time):
    at = datetime.now(UTC) - timedelta(**time)
    return at.isoformat(timespec="milliseconds")


def change(table, **values):
    with engine().begin() as conn:
        conn.execute(update(table).values(**values))


def end(dana, turn_id, step_id, **values):
    body = {"status": "done", "result": "Found it", "detail": None} | values
    return dana.post(f"/api/turns/{turn_id}/steps/{step_id}/end", json=body)


def test_a_step_shows_as_it_starts_and_as_it_ends(dana):
    conversation_id, turn_id = started(dana)
    asked = {"claim_id": "CLM-1012"}
    step_id = step(dana, turn_id, input="CLM-1012", arguments=asked).json()["step_id"]
    change(turn_steps, started_at=ago(seconds=3))
    (going,) = turns_of(dana, conversation_id)[0]["steps"]
    assert (going["tool"], going["kind"], going["input"]) == (
        "get_claim",
        "claims",
        "CLM-1012",
    )
    assert (going["status"], going["arguments"]) == ("working", asked)
    assert 3 <= going["seconds"] < 10
    detail = {"files": [{"file": "plans.yaml", "source": {"owner": "Data"}}]}
    assert end(dana, turn_id, step_id, detail=detail).status_code == 200
    (done,) = turns_of(dana, conversation_id)[0]["steps"]
    assert (done["status"], done["result"], done["detail"]) == (
        "done",
        "Found it",
        detail,
    )
    assert 3 <= done["seconds"] < 10


def test_a_step_ends_once(dana):
    _, turn_id = started(dana)
    step_id = step(dana, turn_id).json()["step_id"]
    end(dana, turn_id, step_id)
    assert end(dana, turn_id, step_id, status="failed").status_code == 404


def test_a_turn_ends_with_its_answer_and_what_it_spent(dana):
    conversation_id, turn_id = started(dana)
    assert finish(dana, turn_id, "**Two** claims.").status_code == 200
    (turn,) = turns_of(dana, conversation_id)
    assert (turn["status"], turn["answer"]) == ("done", "**Two** claims.")
    assert (turn["model_calls"], turn["cost"]) == (2, 0.004)
    again = finish(dana, turn_id)
    assert (again.status_code, again.json()["detail"]) == (409, "Turn 1 is done")


def test_a_failed_turn_says_why_and_the_next_message_goes_ahead(dana):
    conversation_id, turn_id = started(dana)
    step(dana, turn_id)
    failed = dana.post(f"/api/turns/{turn_id}/fail", json={"reason": "boom"} | SPENT)
    assert failed.status_code == 200
    (turn,) = turns_of(dana, conversation_id)
    assert (turn["status"], turn["reason"]) == ("failed", "boom")
    (cut_short,) = turn["steps"]
    assert (cut_short["status"], cut_short["result"]) == (
        "failed",
        "The turn ended before this finished.",
    )
    assert ask(dana, "Again?", conversation_id).status_code == 202


def test_a_turn_is_stopped_twenty_minutes_after_it_started(dana):
    conversation_id, turn_id = started(dana)
    step_id = step(dana, turn_id).json()["step_id"]
    change(turns, working_since=ago(minutes=19))
    assert turns_of(dana, conversation_id)[0]["status"] == "working"
    assert step(dana, turn_id).status_code == 200
    change(turns, working_since=ago(minutes=20, seconds=1))
    (turn,) = turns_of(dana, conversation_id)
    assert turn["status"] == "stopped"
    assert "after 20 minutes" in turn["reason"]
    assert {s["status"] for s in turn["steps"]} == {"failed"}
    late = [step(dana, turn_id), end(dana, turn_id, step_id), finish(dana, turn_id)]
    assert [a.status_code for a in late] == [409] * 3
    assert late[0].json()["detail"] == "Turn 1 is stopped"
    assert ask(dana, "Again?", conversation_id).status_code == 202
    assert [t["status"] for t in turns_of(dana, conversation_id)] == [
        "stopped",
        "working",
    ]


def test_a_turn_that_waits_is_never_stopped_and_starts_its_time_again(dana):
    conversation_id, turn_id = started(dana)
    step_id = paused(dana, turn_id)
    change(turns, working_since=ago(days=3), started_at=ago(days=3))
    assert turns_of(dana, conversation_id)[0]["status"] == "waiting"
    assert answer(dana, conversation_id, step_id).status_code == 202
    assert turns_of(dana, conversation_id)[0]["status"] == "working"
    assert step(dana, turn_id).status_code == 200
    change(turns, working_since=ago(minutes=21))
    assert turns_of(dana, conversation_id)[0]["status"] == "stopped"


def test_a_turns_time_leaves_out_its_wait(dana):
    conversation_id, turn_id = started(dana)
    change(turns, working_since=ago(seconds=30))
    step_id = paused(dana, turn_id)
    change(turns, working_since=ago(hours=5))
    change(turn_steps, started_at=ago(hours=5))
    assert 30 <= turns_of(dana, conversation_id)[0]["seconds"] < 40
    answer(dana, conversation_id, step_id)
    change(turns, working_since=ago(seconds=10))
    end(dana, turn_id, step_id, result="Paid")
    finish(dana, turn_id)
    (turn,) = turns_of(dana, conversation_id)
    assert 40 <= turn["seconds"] < 55
    assert turn["steps"][0]["seconds"] < 10
