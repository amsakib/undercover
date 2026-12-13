"""The Copilot's AgentCore app for a test, worked through our app as the dashboard
does it: a handler sends a message, and reads how the turn ended."""

import time
from collections.abc import Callable
from typing import Any

from starlette.testclient import TestClient

from agent import connections
from agent.copilot import entrypoint, waiting
from agent.tests.stubs import StubModel, stub
from backend import agent_transport
from backend.db import engine
from backend.main import app
from backend.run_records import stop_run
from backend.tests.copilot import answer, ask, turns_of
from backend.tests.records import decide
from backend.tests.tokens import AGENT_KEY, agent_headers, headers

WAIT = 60


def copilot() -> TestClient:
    """A client of the Copilot's app."""
    return TestClient(entrypoint.app, raise_server_exceptions=False)


def invoke(operation: str, **inputs: Any) -> Any:
    """Send the Copilot a payload and return its response."""
    return copilot().post("/invocations", json={"operation": operation, **inputs})


def ping() -> str:
    """What the Copilot's ping says."""
    return copilot().get("/ping").json()["status"]


def work_ended() -> None:
    """Wait until every turn the Copilot is working has ended."""
    deadline = time.monotonic() + WAIT
    while ping() != "Healthy":
        assert time.monotonic() < deadline, "The Copilot is still busy"
        time.sleep(0.01)


def reach_the_copilot(monkeypatch: Any) -> None:
    """Have our app post its payloads to the Copilot's app in this process."""

    def post(url: str, **kwargs: Any) -> Any:
        assert url == "http://127.0.0.1:8081/invocations"
        assert AGENT_KEY not in str(kwargs)
        del kwargs["timeout"]
        return copilot().post("/invocations", **kwargs)

    monkeypatch.setattr(agent_transport.httpx, "post", post)


def scripted(monkeypatch: Any, *replies: Any) -> StubModel:
    """Give the Copilot a scripted model for the turns that follow."""
    model = stub(*replies)
    monkeypatch.setattr(connections, "chat_model", lambda name, effort: model)
    return model


def asked(
    handler: TestClient,
    message: str = "What needs me today?",
    conversation_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Send a message and wait for its turn to end or pause. Return the conversation's
    id and the turn."""
    sent = ask(handler, message, conversation_id)
    assert sent.status_code == 202, sent.json()
    work_ended()
    conversation_id = sent.json()["conversation_id"]
    assert conversation_id is not None
    return conversation_id, turns_of(handler, conversation_id)[-1]


def answered(
    handler: TestClient, conversation_id: str, confirmed: bool = True
) -> dict[str, Any]:
    """Answer the card a conversation is waiting with, wait for the turn to end or
    pause again, and return it."""
    card = turns_of(handler, conversation_id)[-1]["confirmation"]
    sent = answer(handler, conversation_id, card["step_id"], confirmed)
    assert sent.status_code < 300, sent.json()
    work_ended()
    return turns_of(handler, conversation_id)[-1]


def held(claim_id: str = "CLM-1008", payout: float = 2240.0) -> dict[str, Any]:
    """A claim whose approval is over the limit, so it waits for a sign-off."""
    agents = TestClient(app, headers=headers() | agent_headers())
    found = decide(agents, claim_id, payout=payout)
    assert found.json()["status"] == "awaiting_signoff", found.json()
    return found.json()


def tool_answers(messages: list[Any]) -> list[str]:
    """The text of each tool answer the model was shown."""
    return [m.text for m in messages if m.type == "tool"]


class Clock:
    """The clock that waiting goes by, moved on by each sleep, with what happens at a
    given sleep."""

    def __init__(self, monkeypatch: Any) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self.then: dict[int, Callable[[], object]] = {}
        monkeypatch.setattr(waiting, "clock", lambda: self.now)
        monkeypatch.setattr(waiting, "sleep", self.sleep)

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.sleeps.append(seconds)
        self.then.pop(len(self.sleeps), lambda: None)()


def finish(agents: TestClient, run_id: int) -> None:
    """End a run as the agent does."""
    agents.post(f"/api/runs/{run_id}/finish")


def stop(run_id: int, reason: str) -> None:
    """Stop a run partway."""
    with engine().begin() as conn:
        stop_run(conn, run_id, reason)
