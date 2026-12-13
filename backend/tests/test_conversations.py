"""The handlers' conversations with the Copilot: whose each one is, one turn at a time,
the confirmation, and what becomes of a message the Copilot doesn't take."""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.agent_transport import AgentError, Refused, Unknown, Unreachable
from backend.db import engine
from backend.main import app
from backend.routers import conversations
from backend.tables import metadata
from backend.tests.copilot import (
    CARD,
    SPENT,
    Copilot,
    answer,
    as_dana,
    as_marcus,
    ask,
    finish,
    paused,
    started,
    step,
    turns_of,
)
from backend.tests.tokens import agent_headers, headers

NOT_TAKEN = [
    (Refused("Please sign in again"), "Please sign in again"),
    (Unreachable("refused"), "The Copilot isn't running"),
    (AgentError("boom"), "The Copilot answered with an error: boom"),
]


@pytest.fixture(autouse=True)
def copilot(monkeypatch):
    return Copilot(monkeypatch)


@pytest.fixture
def dana():
    return as_dana()


def test_the_first_message_starts_a_conversation_and_its_turn(dana, copilot):
    conversation_id, turn_id = started(dana, "  What needs me\ntoday?  ")
    assert str(UUID(conversation_id)) == conversation_id
    found = dana.get(f"/api/conversations/{conversation_id}").json()
    assert found["title"] == "What needs me today?"
    (turn,) = found["turns"]
    assert (turn["turn_id"], turn["status"]) == (turn_id, "working")
    assert turn["message"] == "What needs me\ntoday?"
    assert turn["steps"] == []
    sign_in = dana.headers["Authorization"].removeprefix("Bearer ")
    payload = {
        "operation": "work_turn",
        "conversation_id": conversation_id,
        "turn_id": turn_id,
        "message": "What needs me\ntoday?",
        "sign_in": sign_in,
    }
    assert copilot.sent == [(payload, conversation_id)]


@pytest.mark.parametrize("message", ["", "   ", "a" * 4001])
def test_a_message_has_something_in_it_and_isnt_endless(dana, copilot, message):
    assert ask(dana, message).status_code == 422
    assert copilot.sent == []


def test_a_handler_sees_only_their_own_newest_first(dana):
    marcus = as_marcus()
    first, turn_id = started(dana, "First?")
    second, _ = started(dana, "Second?")
    theirs, _ = started(marcus, "Third?")
    finish(dana, turn_id)
    ask(dana, "And another thing", first)
    listed = dana.get("/api/conversations").json()
    assert [(c["conversation_id"], c["title"]) for c in listed] == [
        (second, "Second?"),
        (first, "First?"),
    ]
    assert [c["conversation_id"] for c in marcus.get("/api/conversations").json()] == [
        theirs
    ]


def test_another_handlers_conversation_is_a_404(dana, copilot):
    conversation_id, turn_id = started(dana)
    step_id = paused(dana, turn_id)
    marcus = as_marcus()
    sent = len(copilot.sent)
    answers = [
        marcus.get(f"/api/conversations/{conversation_id}"),
        ask(marcus, "Pay it", conversation_id),
        answer(marcus, conversation_id, step_id),
        step(marcus, turn_id),
        finish(marcus, turn_id),
        marcus.post(
            f"/api/turns/{turn_id}/steps/{step_id}/end",
            json={"status": "done", "result": "", "detail": None},
        ),
    ]
    assert [a.status_code for a in answers] == [404] * 6
    missing = marcus.get("/api/conversations/nothing").json()["detail"]
    assert missing == "No conversation nothing"
    assert len(copilot.sent) == sent
    (turn,) = turns_of(dana, conversation_id)
    assert turn["status"] == "waiting"


def test_a_message_is_refused_while_a_turn_works_or_waits(dana):
    conversation_id, turn_id = started(dana)
    refused = ask(dana, "Hello?", conversation_id)
    assert refused.status_code == 409
    assert "still working" in refused.json()["detail"]
    paused(dana, turn_id)
    refused = ask(dana, "Hello?", conversation_id)
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Please answer the confirmation first"
    assert len(turns_of(dana, conversation_id)) == 1


def at_once(*sends):
    """Send requests at the same moment, and return their statuses in order."""
    together = threading.Barrier(len(sends), timeout=10)

    def send(request):
        together.wait()
        return request().status_code

    with ThreadPoolExecutor(len(sends)) as threads:
        return sorted(threads.map(send, sends))


def test_two_messages_at_once_start_one_turn(dana, monkeypatch):
    conversation_id, turn_id = started(dana)
    finish(dana, turn_id)
    together = threading.Barrier(2, timeout=10)
    next_turn = conversations.next_turn

    def meeting(*args):
        together.wait()
        return next_turn(*args)

    monkeypatch.setattr(conversations, "next_turn", meeting)
    statuses = at_once(*[lambda: ask(as_dana(), "Again?", conversation_id)] * 2)
    assert statuses == [202, 409]
    assert len(turns_of(dana, conversation_id)) == 2


def test_the_card_waits_with_its_conversation(dana):
    conversation_id, turn_id = started(dana)
    step_id = paused(dana, turn_id)
    (turn,) = turns_of(dana, conversation_id)
    assert turn["status"] == "waiting"
    assert turn["confirmation"] == {"step_id": step_id, **CARD}
    assert (turn["model_calls"], turn["cost"]) == (2, 0.004)
    assert turn["steps"][0]["status"] == "waiting"


@pytest.mark.parametrize("confirmed", [True, False])
def test_an_answer_goes_to_the_copilot_with_the_sign_in(dana, copilot, confirmed):
    conversation_id, turn_id = started(dana)
    step_id = paused(dana, turn_id)
    assert answer(dana, conversation_id, step_id, confirmed).status_code == 202
    payload, session = copilot.sent[-1]
    assert session == conversation_id
    assert payload == {
        "operation": "answer_confirmation",
        "conversation_id": conversation_id,
        "turn_id": turn_id,
        "confirmed": confirmed,
        "sign_in": dana.headers["Authorization"].removeprefix("Bearer "),
    }
    (turn,) = turns_of(dana, conversation_id)
    assert (turn["status"], turn["confirmation"]) == ("working", None)


def test_of_two_answers_at_once_one_counts(dana, copilot):
    conversation_id, turn_id = started(dana)
    step_id = paused(dana, turn_id)
    press = [lambda: answer(as_dana(), conversation_id, step_id)] * 2
    assert at_once(*press) == [202, 409]
    assert len(copilot.sent) == 2


def test_an_earlier_cards_answer_doesnt_count_for_the_next(dana):
    conversation_id, turn_id = started(dana)
    first = paused(dana, turn_id)
    answer(dana, conversation_id, first)
    second = paused(dana, turn_id)
    assert answer(dana, conversation_id, first).status_code == 409
    assert answer(dana, conversation_id, second).status_code == 202


@pytest.mark.parametrize(("error", "reason"), NOT_TAKEN)
def test_a_message_the_copilot_doesnt_take_is_a_failed_turn(
    dana, copilot, error, reason
):
    copilot.error = error
    conversation_id, _ = started(dana)
    (turn,) = turns_of(dana, conversation_id)
    assert (turn["status"], turn["reason"]) == ("failed", reason)
    copilot.error = None
    assert ask(dana, "Again?", conversation_id).status_code == 202


@pytest.mark.parametrize(("error", "reason"), NOT_TAKEN)
def test_an_answer_the_copilot_doesnt_take_leaves_the_card(
    dana, copilot, error, reason
):
    conversation_id, turn_id = started(dana)
    step_id = paused(dana, turn_id)
    copilot.error = error
    refused = answer(dana, conversation_id, step_id)
    assert (refused.status_code, refused.json()["detail"]) == (503, reason)
    (turn,) = turns_of(dana, conversation_id)
    assert turn["confirmation"] == {"step_id": step_id, **CARD}
    copilot.error = None
    assert answer(dana, conversation_id, step_id).status_code == 202


def test_a_turn_nobody_knows_about_is_left_working(dana, copilot):
    copilot.error = Unknown("timed out")
    conversation_id, _ = started(dana)
    assert turns_of(dana, conversation_id)[0]["status"] == "working"


ROUTES = [
    ("post", "/api/conversations/start", {"message": "Hello"}),
    ("get", "/api/conversations", None),
    ("get", "/api/conversations/1", None),
    ("post", "/api/conversations/1/messages", {"message": "Hello"}),
    ("post", "/api/conversations/1/confirmation", {"step_id": 1, "confirmed": True}),
    (
        "post",
        "/api/turns/1/steps",
        {"tool": "get_queue", "kind": "claims", "input": "", "arguments": {}},
    ),
    (
        "post",
        "/api/turns/1/steps/1/end",
        {"status": "done", "result": "", "detail": None},
    ),
    ("post", "/api/turns/1/finish", {"answer": "Yes"} | SPENT),
    ("post", "/api/turns/1/pause", {"step_id": 1, "card": CARD} | SPENT),
    ("post", "/api/turns/1/fail", {"reason": "boom"} | SPENT),
    ("get", "/api/customers?name=maya", None),
    ("get", "/api/customers/CUS-3001", None),
    ("get", "/api/success-criteria", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_each_route_needs_a_signed_in_handler(copilot, method, path, body):
    for sent in ({}, agent_headers()):
        response = TestClient(app).request(method, path, json=body, headers=sent)
        assert response.status_code == 401
    assert copilot.sent == []


def test_the_sign_in_is_never_saved_or_logged(copilot, caplog):
    dana = as_dana()
    sign_in = headers()["Authorization"].removeprefix("Bearer ")
    dana.headers["Authorization"] = f"Bearer {sign_in}"
    with caplog.at_level(logging.DEBUG):
        conversation_id, turn_id = started(dana)
        step_id = paused(dana, turn_id)
        copilot.error = AgentError("boom")
        answer(dana, conversation_id, step_id)
        copilot.error = None
        answer(dana, conversation_id, step_id)
        finish(dana, turn_id)
        copilot.error = Unknown("timed out")
        ask(dana, "And now?", conversation_id)
    assert [p["sign_in"] for p, _ in copilot.sent] == [sign_in] * 4
    assert "The Copilot didn't accept answer_confirmation: boom" in caplog.text
    assert sign_in not in caplog.text
    with engine().connect() as conn:
        for table in metadata.sorted_tables:
            assert sign_in not in str(conn.execute(select(table)).all()), table
