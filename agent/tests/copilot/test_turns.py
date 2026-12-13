"""A turn from the handler's message to its answer, and the ways one ends early."""

import itertools

import pytest
from langchain_core.exceptions import ModelError, ModelRateLimitError
from langchain_core.messages import AIMessage
from pydantic import SecretStr
from sqlalchemy import update

from agent import connections
from agent.copilot import api, cards, turns
from agent.tests.copilot.playing import (
    answered,
    asked,
    held,
    scripted,
    tool_answers,
)
from agent.tests.stubs import COST, call
from backend.db import engine
from backend.tables import turns as turn_rows
from backend.tests.copilot import turns_of
from backend.tests.tokens import DANA, MARCUS, token

ANSWER = AIMessage(content="Nothing **needs** you today.")


def test_the_copilot_looks_something_up_and_answers(dana, monkeypatch):
    shown = []

    def reads(messages):
        shown.extend(tool_answers(messages))
        return ANSWER

    scripted(monkeypatch, call("get_claim", {"claim_id": "CLM-1001"}), reads)
    _, turn = asked(dana, "Tell me about CLM-1001.")
    assert (turn["status"], turn["answer"]) == ("done", "Nothing **needs** you today.")
    assert (turn["model_calls"], turn["cost"]) == (2, pytest.approx(2 * COST))
    (card,) = turn["steps"]
    assert (card["tool"], card["kind"], card["input"]) == (
        "get_claim",
        "claims",
        "CLM-1001",
    )
    assert card["status"] == "done"
    assert "Maya Patel" in shown[0]
    assert card["result"] == cards.shortened(shown[0], cards.RESULT_LIMIT)


def test_the_next_message_goes_on_from_the_last(dana, monkeypatch):
    scripted(monkeypatch, ANSWER)
    conversation_id, _ = asked(dana, "What needs me today?")
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(messages) or ANSWER)
    asked(dana, "And tomorrow?", conversation_id)
    *earlier, latest = [m.text for m in seen[1:]]
    assert earlier == ["What needs me today?", ANSWER.text]
    assert latest.startswith("And tomorrow?")


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ModelRateLimitError("429"), "The model is over its rate limit."),
        (ModelError("bad gateway"), "The model's provider failed: bad gateway"),
        (ValueError("x" * 900), "Something went wrong: ValueError: xxx"),
    ],
)
def test_a_turn_the_model_fails_says_why_and_the_next_works(
    dana, monkeypatch, error, reason
):
    lookup = call("get_claim", {"claim_id": "CLM-1001"})
    scripted(monkeypatch, lookup, *itertools.repeat(error, 20))
    conversation_id, turn = asked(dana)
    assert turn["status"] == "failed"
    assert turn["reason"].startswith(reason)
    assert len(turn["reason"]) <= turns.REASON_LIMIT
    assert turn["model_calls"] == 1
    scripted(monkeypatch, ANSWER)
    _, turn = asked(dana, "Try again.", conversation_id)
    assert (turn["status"], turn["model_calls"]) == ("done", 1)


def test_an_empty_answer_fails_the_turn(dana, monkeypatch):
    scripted(monkeypatch, AIMessage(content=" "))
    _, turn = asked(dana)
    assert turn["status"] == "failed"
    assert turn["reason"] == "The model gave an empty answer. Please ask again."


def stopped(turn_id):
    """Put a turn's start far enough back that the app has stopped it."""
    with engine().begin() as conn:
        conn.execute(
            update(turn_rows)
            .where(turn_rows.c.turn_id == turn_id)
            .values(working_since="2026-01-01T00:00:00+00:00")
        )


def test_a_stopped_turn_ends_before_its_next_tool(
    dana, monkeypatch, claim_agent, caplog
):
    def acts(messages):
        stopped(1)
        return call("start_dispatch")

    scripted(monkeypatch, acts)
    conversation_id, turn = asked(dana, "Start a dispatch.")
    assert (turn["status"], turn["steps"]) == ("stopped", [])
    assert claim_agent == []
    assert dana.get("/api/dispatches/latest").json() is None
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(messages) or ANSWER)
    _, turn = asked(dana, "Did it start?", conversation_id)
    assert turn["status"] == "done"
    assert tool_answers(seen) == [turns.CUT_SHORT]


def test_a_turn_cut_short_partway_through_a_step_leaves_the_next_working(
    dana, monkeypatch
):
    scripted(
        monkeypatch,
        AIMessage(
            content="",
            tool_calls=[
                {"name": "get_claim", "args": {"claim_id": "CLM-1001"}, "id": "1"},
                {"name": "get_settings", "args": {}, "id": "2"},
            ],
        ),
    )
    end = api.end_step
    monkeypatch.setattr(api, "end_step", lambda *args: 1 / 0)
    conversation_id, turn = asked(dana)
    assert turn["status"] == "failed"
    monkeypatch.setattr(api, "end_step", end)
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(messages) or ANSWER)
    _, turn = asked(dana, "Try again.", conversation_id)
    assert turn["status"] == "done"
    assert tool_answers(seen) == [turns.CUT_SHORT] * 2


def test_the_26th_model_call_fails_the_turn(dana, monkeypatch):
    lookups = (call("get_settings", n=str(n)) for n in itertools.count())
    scripted(monkeypatch, *itertools.islice(lookups, 30))
    conversation_id, turn = asked(dana)
    assert (turn["status"], turn["model_calls"]) == ("failed", 25)
    assert turn["reason"] == "This needed more than 25 model calls, so it stopped."
    scripted(monkeypatch, ANSWER)
    _, turn = asked(dana, "Never mind.", conversation_id)
    assert (turn["status"], turn["model_calls"]) == ("done", 1)


def test_a_resume_keeps_the_turns_count(dana, monkeypatch):
    held()
    lookups = [call("get_settings", n=f"a{n}") for n in range(23)]
    more = [call("get_settings", n=f"b{n}") for n in range(5)]
    asks = call("sign_off_claim", {"claim_id": "CLM-1008"}, "s")
    scripted(monkeypatch, *lookups, asks, *more)
    conversation_id, turn = asked(dana, "Sign off CLM-1008.")
    assert (turn["status"], turn["model_calls"]) == ("waiting", 24)
    turn = answered(dana, conversation_id)
    assert (turn["status"], turn["model_calls"]) == ("failed", 25)


def test_a_lost_saved_state_fails_the_answer(dana, monkeypatch):
    held()
    scripted(monkeypatch, call("sign_off_claim", {"claim_id": "CLM-1008"}))
    conversation_id, _ = asked(dana, "Sign off CLM-1008.")
    connections.memory.cache_clear()
    turn = answered(dana, conversation_id)
    assert (turn["status"], turn["reason"]) == ("failed", turns.STATE_GONE)
    assert dana.get("/api/claims/CLM-1008").json()["payment"] is None


def test_the_model_is_free_at_low_effort_unless_one_is_set(monkeypatch):
    built = []

    def chat_model(name, effort):
        built.append((name, effort))
        return scripted(monkeypatch)

    for name in (None, "some/other-model"):
        monkeypatch.setattr(connections, "chat_model", chat_model)
        if name:
            monkeypatch.setenv("MODEL_NAME", name)
        turns.prepare(SecretStr(token()), "a-conversation", 1)
    assert built == [
        ("openrouter/free", "low"),
        ("some/other-model", connections.NO_EFFORT),
    ]


@pytest.mark.parametrize(
    ("email", "who", "may"),
    [
        (DANA, "Dana Whitfield, Senior Claims Handler", "They can sign off"),
        (MARCUS, "Marcus Oyelaran, ", "They can't sign off"),
    ],
)
def test_the_instructions_say_who_its_for_and_the_criteria(
    monkeypatch, email, who, may
):
    scripted(monkeypatch)
    turn = turns.prepare(SecretStr(token(email)), "a-conversation", 1)
    text = turns.instructions_for(turn.context)
    assert who in text
    assert may in text
    assert "at least 70% of claims handled straight through" in text
    assert "at least 60% on the whole held-out set" in text
    assert "The approval limit is $1,000.00" in text
    for page in ("Settings page", "Improvement page", "Configuration page"):
        assert page in text
    assert "{" not in text


def test_each_turn_starts_with_what_needs_a_handler_now(dana, monkeypatch):
    """So an answer never goes by what an earlier one in the conversation said."""
    given = []

    def reads(messages):
        given.append([m.text for m in messages if m.type == "human"])
        return ANSWER

    scripted(monkeypatch, reads, reads)
    conversation_id, _ = asked(dana, "First.")
    assert "Held for a sign-off, and not paid: none" in given[0][0]
    claim = held("CLM-1008")
    asked(dana, "Second.", conversation_id)
    first, second = given[1]
    assert first == "First."
    assert "Held for a sign-off, and not paid: CLM-1008 $2,240.00" in second
    assert claim["summary"] not in second


def test_turns_of_a_conversation_are_kept_apart_from_another(dana, monkeypatch):
    scripted(monkeypatch, ANSWER)
    first, _ = asked(dana, "First.")
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(messages) or ANSWER)
    second, _ = asked(dana, "Second.")
    (only,) = seen[1:]
    assert only.text.startswith("Second.")
    assert len(turns_of(dana, first)) == len(turns_of(dana, second)) == 1
