"""The agent's AgentCore app: nothing before its first request, who it answers, the
payloads it takes, and its ping."""

import subprocess
import sys
import threading

import pytest

from agent import background, harness
from agent.entrypoint import app
from agent.tests.serving import KEY, agent, ask, ping, work_ended

QUIET = """
import asyncio, os, socket, threading

def fail(*args, **kwargs):
    raise AssertionError("Something was opened")

socket.socket.connect = fail
socket.create_connection = fail
import bedrock_agentcore.identity.auth as identity
identity.requires_api_key = fail
from agent import connections
from agent.entrypoint import app, readiness

async def starts():
    async with app.router.lifespan_context(app):
        assert threading.active_count() == 1, threading.enumerate()

asyncio.run(starts())
assert connections.pool.cache_info().currsize == 0
assert not readiness.done
assert "UNDERCOVER_API_KEY" not in os.environ
"""


def test_nothing_happens_before_the_first_request(monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@127.0.0.1:9/db")
    monkeypatch.setenv("AGENTCORE_CREDENTIAL_UNDERCOVER_API_KEY_NAME", "the-key")
    started = subprocess.run(  # noqa: S603 a script of the test's own
        [sys.executable, "-c", QUIET], capture_output=True, text=True, check=False
    )
    assert started.returncode == 0, started.stderr


def test_the_harness_is_told_when_the_app_stops():
    with agent():
        assert not harness.stopping.is_set()
    assert harness.stopping.is_set()


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer clé"}],
)
def test_a_request_without_the_key_starts_nothing(headers):
    payload = {"operation": "start_dispatch", "concurrency": 3}
    sent = {name: value.encode() for name, value in headers.items()}
    response = agent().post("/invocations", json=payload, headers=sent)
    assert response.status_code == 401
    assert response.json() == {"error": "The agent's key is missing or wrong"}
    assert ping() == "Healthy"


def test_with_no_key_set_every_request_is_refused(monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    for headers in ({}, {"Authorization": "Bearer "}):
        payload = {"operation": "start_dispatch", "concurrency": 3}
        response = agent().post("/invocations", json=payload, headers=headers)
        assert response.status_code == 401


def test_the_health_check_needs_no_key():
    response = agent().post("/invocations", json={"operation": "health"})
    assert response.status_code == 200
    assert response.json() == {"healthy": True}


@pytest.mark.parametrize(
    ("payload", "wrong"),
    [
        ({"operation": "dance"}, "'dance' found using 'operation' does not match"),
        ({"concurrency": 3}, "Unable to extract tag using discriminator 'operation'"),
        ({"operation": "start_dispatch"}, "concurrency: Field required"),
        (
            {"operation": "start_dispatch", "concurrency": "three"},
            "concurrency: Input should be a valid integer",
        ),
        (
            {"operation": "start_dispatch", "concurrency": 0},
            "concurrency: Input should be greater than or equal to 1",
        ),
        (
            {"operation": "resume_claim", "claim_id": "CLM-1001", "note": "Pay"},
            "note: Extra inputs are not permitted",
        ),
        (["start_dispatch"], "Input should be a valid dictionary"),
        ("health", "Input should be a valid dictionary"),
    ],
)
def test_a_wrong_payload_is_told_what_is_wrong(payload, wrong):
    response = agent().post("/invocations", json=payload, headers=KEY)
    assert response.status_code == 400
    assert wrong in response.json()["error"]
    assert ping() == "Healthy"


def breaks():
    raise RuntimeError("boom")


@pytest.mark.parametrize("end", [lambda: "done", breaks])
def test_the_ping_is_busy_until_the_work_ends(end):
    release = threading.Event()

    def work():
        release.wait(5)
        return end()

    assert ping() == "Healthy"
    background.start(app, "Some work", work)
    assert ping() == "HealthyBusy"
    release.set()
    work_ended()
    assert ask("health") == {"healthy": True}
