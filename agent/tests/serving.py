"""The agent's AgentCore app for a test, called as the app calls it."""

import time
from typing import Any

from starlette.testclient import TestClient

from agent import entrypoint
from backend import agent_transport
from backend.tests.tokens import AGENT_KEY

WAIT = 60
KEY = {"Authorization": f"Bearer {AGENT_KEY}"}


def agent() -> TestClient:
    """A client of the agent's app, which sends no key unless it's told to."""
    return TestClient(entrypoint.app, raise_server_exceptions=False)


def ask(operation: str, **inputs: Any) -> Any:
    """Send the agent a payload with its key, and return its answer."""
    payload = {"operation": operation, **inputs}
    response = agent().post("/invocations", json=payload, headers=KEY)
    assert response.status_code == 200, response.json()
    return response.json()


def ping() -> str:
    """What the agent's ping says."""
    return agent().get("/ping").json()["status"]


def work_ended() -> None:
    """Wait until everything the agent is working on has ended."""
    deadline = time.monotonic() + WAIT
    while ping() != "Healthy":
        assert time.monotonic() < deadline, "The agent is still busy"
        time.sleep(0.01)


def reach_the_agent(monkeypatch: Any) -> None:
    """Have the backend post its payloads to the agent's app in this process."""

    def post(url: str, **kwargs: Any) -> Any:
        assert url.endswith("/invocations")
        del kwargs["timeout"]
        return agent().post("/invocations", **kwargs)

    monkeypatch.setattr(agent_transport.httpx, "post", post)
