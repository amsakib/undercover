"""The two routes to the agent, each with a stand-in: what a payload is sent with, and
the outcome that each answer, failure and timeout gives."""

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from botocore import exceptions as aws

from backend import agent_transport
from backend.agent_transport import (
    AgentError,
    Refused,
    Unknown,
    Unreachable,
    send,
    send_to_copilot,
)
from backend.tests.tokens import AGENT_KEY

PAYLOAD = {"operation": "work_run", "run_id": 1}
RUNTIME = "arn:aws:bedrock-agentcore:eu-west-1:111122223333:runtime/agent-1"
ENDPOINT = "https://runtime.test"
CONVERSATION = "3f0c9d8e-5b7a-4c1d-9e2f-1a2b3c4d5e6f"
TURN = {"operation": "work_turn", "sign_in": "a-sign-in"}
COPILOT_RUNTIME = "arn:aws:bedrock-agentcore:eu-west-1:111122223333:runtime/copilot-1"


class Laptop:
    """Stands in for the agent at UNDERCOVER_AGENT."""

    def __init__(self, monkeypatch):
        self.calls = []
        monkeypatch.setenv("UNDERCOVER_AGENT", "http://agent.test")
        monkeypatch.setattr(httpx, "post", self.post)
        self.accepts()

    def accepts(self):
        self.answers(b'{"accepted": true}')

    def answers(self, content, status=200):
        self.outcome = httpx.Response(status, content=content)

    def fails(self, error):
        self.outcome = error

    def post(self, url, **kwargs):
        self.calls.append(SimpleNamespace(url=url, **kwargs))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class Runtime:
    """Stands in for boto3's client for AgentCore Runtime."""

    def __init__(self, monkeypatch):
        self.calls = []
        monkeypatch.setenv("UNDERCOVER_AGENT_RUNTIME", RUNTIME)
        monkeypatch.setattr(agent_transport, "runtime_client", lambda: self)
        monkeypatch.setattr(httpx, "post", None)
        self.accepts()

    def accepts(self):
        self.answers(b'{"accepted": true}')

    def answers(self, content):
        self.outcome = content

    def fails(self, error):
        self.outcome = error

    def invoke_agent_runtime(self, **kwargs):
        self.calls.append(SimpleNamespace(**kwargs))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return {"response": BytesIO(self.outcome)}


@pytest.fixture
def laptop(monkeypatch):
    return Laptop(monkeypatch)


@pytest.fixture
def runtime(monkeypatch):
    return Runtime(monkeypatch)


@pytest.fixture(params=[Laptop, Runtime])
def route(request, monkeypatch):
    return request.param(monkeypatch)


def test_only_the_transport_reaches_the_agent():
    here = Path(agent_transport.__file__)
    for path in [*here.parent.glob("*.py"), *here.parent.glob("routers/*.py")]:
        if path != here:
            text = path.read_text()
            assert "httpx" not in text, path
            assert "boto3" not in text, path


def test_the_laptop_route_posts_the_payload_with_the_key(laptop):
    send(PAYLOAD)
    (call,) = laptop.calls
    assert call.url == "http://agent.test/invocations"
    assert call.json == PAYLOAD
    assert call.headers == {"Authorization": f"Bearer {AGENT_KEY}"}
    assert call.timeout == 10


def test_the_agent_is_on_port_8080_unless_the_setting_says(laptop, monkeypatch):
    monkeypatch.delenv("UNDERCOVER_AGENT")
    send(PAYLOAD)
    assert laptop.calls[0].url == "http://127.0.0.1:8080/invocations"


def test_the_runtime_route_starts_a_session_for_each_payload_and_sends_no_key(runtime):
    send(PAYLOAD)
    send(PAYLOAD)
    for call in runtime.calls:
        assert call.agentRuntimeArn == RUNTIME
        assert json.loads(call.payload) == PAYLOAD
        assert AGENT_KEY not in str(call)
    sessions = {call.runtimeSessionId for call in runtime.calls}
    assert len(sessions) == 2
    assert all(len(session) >= 33 for session in sessions)


def test_the_runtime_client_makes_one_attempt_in_the_apps_region(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    agent_transport.runtime_client.cache_clear()
    meta = agent_transport.runtime_client().meta
    agent_transport.runtime_client.cache_clear()
    assert meta.region_name == "eu-west-1"
    assert meta.config.retries["total_max_attempts"] == 1
    assert meta.config.connect_timeout == 5
    assert meta.config.read_timeout == 20


def test_the_copilot_is_posted_its_payload_without_the_key(laptop, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_COPILOT", "http://copilot.test")
    send_to_copilot(TURN, CONVERSATION)
    (call,) = laptop.calls
    assert call.url == "http://copilot.test/invocations"
    assert call.json == TURN
    assert call.headers == {}
    assert AGENT_KEY not in str(call)


def test_the_copilot_is_on_port_8081_unless_the_setting_says(laptop, monkeypatch):
    monkeypatch.delenv("UNDERCOVER_COPILOT", raising=False)
    send_to_copilot(TURN, CONVERSATION)
    assert laptop.calls[0].url == "http://127.0.0.1:8081/invocations"


def test_the_copilots_runtime_gets_the_conversations_session_and_no_key(
    runtime, monkeypatch
):
    monkeypatch.setenv("UNDERCOVER_COPILOT_RUNTIME", COPILOT_RUNTIME)
    for _ in range(2):
        send_to_copilot(TURN, CONVERSATION)
    for call in runtime.calls:
        assert call.agentRuntimeArn == COPILOT_RUNTIME
        assert call.runtimeSessionId == CONVERSATION
        assert json.loads(call.payload) == TURN
        assert AGENT_KEY not in str(call)


CONFLICT = aws.ClientError(
    {"Error": {"Code": "RetryableConflictException", "Message": "Session is stopping"}},
    "InvokeAgentRuntime",
)
THROTTLED = aws.ClientError(
    {"Error": {"Code": "ThrottlingException", "Message": "Slow down"}},
    "InvokeAgentRuntime",
)


@pytest.fixture
def waits(monkeypatch):
    """The waits between attempts, none of them real."""
    found = []
    monkeypatch.setattr(agent_transport.time, "sleep", found.append)
    monkeypatch.setenv("UNDERCOVER_COPILOT_RUNTIME", COPILOT_RUNTIME)
    return found


def test_the_copilots_payload_is_sent_again_after_a_conflict(
    runtime, waits, monkeypatch
):
    outcomes = iter([CONFLICT, CONFLICT, b'{"accepted": true}'])

    def invoke(**kwargs):
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return {"response": BytesIO(outcome)}

    monkeypatch.setattr(runtime, "invoke_agent_runtime", invoke)
    send_to_copilot(TURN, CONVERSATION)
    assert waits == [0.5, 1.0]


def test_a_conflict_that_lasts_is_an_error_after_three_more_attempts(runtime, waits):
    runtime.fails(CONFLICT)
    with pytest.raises(AgentError, match="^Session is stopping$"):
        send_to_copilot(TURN, CONVERSATION)
    assert len(runtime.calls) == 4
    assert waits == [0.5, 1.0, 2.0]


@pytest.mark.parametrize(
    ("error", "outcome"),
    [(THROTTLED, AgentError), (aws.ReadTimeoutError(endpoint_url=ENDPOINT), Unknown)],
)
def test_no_other_failure_is_tried_again(runtime, waits, error, outcome):
    runtime.fails(error)
    with pytest.raises(outcome):
        send_to_copilot(TURN, CONVERSATION)
    assert len(runtime.calls) == 1


def test_the_claim_agent_gets_one_attempt_even_after_a_conflict(runtime, waits):
    runtime.fails(CONFLICT)
    with pytest.raises(AgentError):
        send(PAYLOAD)
    assert len(runtime.calls) == 1


def test_a_refusal_comes_back_with_its_reason(route):
    route.answers(b'{"refused": "A dispatch is running"}')
    with pytest.raises(Refused, match="^A dispatch is running$"):
        send(PAYLOAD)


@pytest.mark.parametrize("content", [b'{"accepted": tr', b"", b"[]", b"{}", b"\xff"])
def test_an_answer_cut_off_or_unreadable_is_unknown(route, content):
    route.answers(content)
    with pytest.raises(Unknown):
        send(PAYLOAD)


@pytest.mark.parametrize(
    ("status", "content", "reason"),
    [
        (500, b'{"error": "Identity is down"}', "^Identity is down$"),
        (401, b'{"error": "The agent\'s key is missing or wrong"}', "key is missing"),
        (502, b"<html>", "^502 Bad Gateway$"),
    ],
)
def test_an_error_answer_on_the_laptop_route(laptop, status, content, reason):
    laptop.answers(content, status)
    with pytest.raises(AgentError, match=reason):
        send(PAYLOAD)


def test_an_error_answer_on_the_runtime_route(runtime):
    found = {"Error": {"Code": "RuntimeClientError", "Message": "Received error (500)"}}
    runtime.fails(aws.ClientError(found, "InvokeAgentRuntime"))
    with pytest.raises(AgentError, match=r"^Received error \(500\)$"):
        send(PAYLOAD)


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (httpx.ConnectError("refused"), Unreachable),
        (httpx.ConnectTimeout("timed out"), Unreachable),
        (httpx.ReadTimeout("timed out"), Unknown),
        (httpx.RemoteProtocolError("disconnected"), Unknown),
    ],
)
def test_a_failed_call_on_the_laptop_route(laptop, error, outcome):
    laptop.fails(error)
    with pytest.raises(outcome):
        send(PAYLOAD)


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (aws.EndpointConnectionError(endpoint_url=ENDPOINT), Unreachable),
        (aws.ConnectTimeoutError(endpoint_url=ENDPOINT), Unreachable),
        (aws.NoCredentialsError(), Unreachable),
        (aws.NoRegionError(), Unreachable),
        (aws.ReadTimeoutError(endpoint_url=ENDPOINT), Unknown),
        (aws.ConnectionClosedError(endpoint_url=ENDPOINT), Unknown),
    ],
)
def test_a_failed_call_on_the_runtime_route(runtime, error, outcome):
    runtime.fails(error)
    with pytest.raises(outcome):
        send(PAYLOAD)


def test_a_failure_reading_the_answer_on_the_runtime_route_is_unknown(
    runtime, monkeypatch
):
    class CutOff:
        def read(self):
            raise aws.ResponseStreamingError(error="cut off")

    monkeypatch.setattr(
        runtime, "invoke_agent_runtime", lambda **_: {"response": CutOff()}
    )
    with pytest.raises(Unknown):
        send(PAYLOAD)
