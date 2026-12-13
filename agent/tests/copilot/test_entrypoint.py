"""The Copilot's AgentCore app: nothing before its first request, the payloads it takes,
who it works for, its ping, and the sign-in it never keeps."""

import logging
import subprocess
import sys
import threading

import pytest
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelError
from langchain_core.messages import AIMessage
from sqlalchemy import select

from agent import connections
from agent.copilot import entrypoint
from agent.tests.copilot.playing import (
    answered,
    asked,
    held,
    invoke,
    ping,
    scripted,
    work_ended,
)
from agent.tests.stubs import StandInStore, call
from backend.db import engine
from backend.main import app
from backend.tables import metadata
from backend.tests.copilot import ask, turns_of
from backend.tests.tokens import token

QUIET = """
import asyncio, os, socket, threading

def fail(*args, **kwargs):
    raise AssertionError("Something was opened")

socket.socket.connect = fail
socket.create_connection = fail
import bedrock_agentcore.identity.auth as identity
identity.requires_api_key = fail
from agent import connections
from agent.copilot.entrypoint import app, readiness

async def starts():
    async with app.router.lifespan_context(app):
        assert threading.active_count() == 1, threading.enumerate()

asyncio.run(starts())
assert connections.pool.cache_info().currsize == 0
assert not readiness.done
assert "OPENROUTER_API_KEY" not in os.environ
"""
ANSWER = AIMessage(content="Nothing needs you.")
TURN = {"conversation_id": "a-conversation", "turn_id": 1}


def test_nothing_happens_before_the_first_request(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@127.0.0.1:9/db")
    monkeypatch.setenv("AGENTCORE_CREDENTIAL_OPENROUTER_API_KEY_NAME", "the-key")
    started = subprocess.run(  # noqa: S603 a script of the test's own
        [sys.executable, "-c", QUIET], capture_output=True, text=True, check=False
    )
    assert started.returncode == 0, started.stderr


def test_it_asks_identity_for_its_own_credentials_only():
    assert entrypoint.readiness.credentials == ("OPENROUTER_API_KEY", "DATABASE_URL")


def test_the_health_check():
    response = invoke("health")
    assert (response.status_code, response.json()) == (200, {"healthy": True})


@pytest.mark.parametrize(
    ("payload", "wrong"),
    [
        ({"operation": "work_claim"}, "'work_claim'"),
        ({"operation": "work_turn", **TURN, "message": "Hello"}, "sign_in"),
        (
            {"operation": "answer_confirmation", **TURN, "confirmed": "yes"},
            "confirmed",
        ),
    ],
)
def test_a_wrong_payload_is_a_400_that_never_shows_the_sign_in(payload, wrong, caplog):
    secret = {} if wrong == "sign_in" else {"sign_in": "a-secret-sign-in"}
    response = invoke(**(payload | secret))
    assert response.status_code == 400
    assert wrong in str(response.json())
    assert "a-secret-sign-in" not in response.text + caplog.text


def test_the_ping_is_busy_while_a_turn_works(dana, monkeypatch):
    going, go_on = threading.Event(), threading.Event()

    def waits(messages):
        going.set()
        assert go_on.wait(10)
        return ANSWER

    scripted(monkeypatch, waits)
    sent = ask(dana)
    assert sent.status_code == 202
    assert going.wait(10)
    assert ping() == "HealthyBusy"
    (turn,) = turns_of(dana, sent.json()["conversation_id"])
    assert turn["status"] == "working"
    go_on.set()
    work_ended()
    assert ping() == "Healthy"


@pytest.mark.parametrize(
    ("operation", "asked_for"),
    [("work_turn", {"message": "Hello"}), ("answer_confirmation", {"confirmed": True})],
)
@pytest.mark.parametrize("email_or_age", ["stranger@example.com", -60])
def test_a_sign_in_the_app_doesnt_accept_is_refused_before_any_model_call(
    monkeypatch, operation, asked_for, email_or_age
):
    model = scripted(monkeypatch, ANSWER)
    expired = isinstance(email_or_age, int)
    sign_in = token(expires_in=email_or_age) if expired else token(email_or_age)
    response = invoke(operation, **TURN, **asked_for, sign_in=sign_in)
    assert response.status_code == 200
    assert response.json()["refused"]
    assert ping() == "Healthy"
    assert next(model.replies) is ANSWER
    assert connections.memory().storage == {}


def all_saved():
    """Everything saved: each table of ours, and each checkpoint."""
    saver = connections.memory()
    checkpoints = [saver.storage, saver.writes, saver.blobs]
    with engine().connect() as conn:
        tables = [conn.execute(select(t)).all() for t in metadata.sorted_tables]
    return str(tables) + str(checkpoints)


def test_the_sign_in_is_never_saved_or_logged(monkeypatch, caplog, capfd):
    sign_in, store = token(), StandInStore()
    monkeypatch.setattr(connections, "memory_store", lambda setting: store)
    dana = TestClient(app, headers={"Authorization": f"Bearer {sign_in}"})
    held()
    lookup = call("get_claim", {"claim_id": "CLM-9999"})
    asks = call("sign_off_claim", {"claim_id": "CLM-1008"})
    with caplog.at_level(logging.DEBUG):
        scripted(monkeypatch, lookup, asks, ANSWER)
        conversation_id, _ = asked(dana, "Sign off CLM-1008.")
        assert answered(dana, conversation_id)["status"] == "done"
        scripted(monkeypatch, lookup, *[ModelError("bad gateway")] * 20)
        assert asked(dana, "And?", conversation_id)[1]["status"] == "failed"
        monkeypatch.setattr(
            "agent.copilot.api.signed_in", lambda sign_in: {"name": "Dana"}
        )
        assert asked(dana, "And?", conversation_id)[1]["status"] == "failed"
    saved = all_saved() + str(store.events) + str(store.searches)
    logged = caplog.text + "".join(capfd.readouterr())
    assert "CLM-1008" in saved
    assert len(store.events) == 2
    assert "failed" in logged
    signature = sign_in.rsplit(".", 1)[-1]
    for secret in (sign_in, signature):
        assert secret not in saved
        assert secret not in logged
