import pytest
from fastapi.testclient import TestClient

from agent import api, connections, entrypoint, graph, harness
from agent.readiness import Readiness
from agent.tests.standins import context_layer as serve_context_layer
from agent.tests.standins import stand_in_gateway
from agent.tests.stubs import check_with, passes
from backend import agent_service, auth, judge
from backend.main import app
from backend.tests.judging import Judge
from backend.tests.tokens import AGENT_KEY, Keys, headers


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))


@pytest.fixture(autouse=True)
def the_agents_key(monkeypatch):
    monkeypatch.setenv("UNDERCOVER_API_KEY", AGENT_KEY)


@pytest.fixture(autouse=True)
def local_backend(monkeypatch):
    client = TestClient(app, base_url="http://testserver/api", headers=headers())
    monkeypatch.setattr(api, "backend", lambda: client)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(graph, "RETRY_DELAY", 0.0)
    monkeypatch.setattr(graph, "RATE_LIMIT_DELAY", 0.0)


@pytest.fixture(autouse=True)
def no_outside_services(monkeypatch):
    for name in (
        "DATABASE_URL",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "MODEL_NAME",
        "MODEL_REQUESTS_PER_MINUTE",
        "UNDERCOVER_AGENT_RUNTIME",
        "UNDERCOVER_API",
        "UNDERCOVER_CONTEXT",
        "UNDERCOVER_COPILOT_MEMORY_ID",
        "UNDERCOVER_COPILOT_RUNTIME",
        "UNDERCOVER_GATEWAY_URL",
        "UNDERCOVER_MEMORY_ID",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def resumed(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(agent_service, "resume", calls.append)
    return calls


@pytest.fixture(autouse=True)
def not_ready_yet(monkeypatch):
    """Each test's first request to the agent gets it ready, and none finds the
    agent stopping."""
    monkeypatch.setattr(entrypoint, "readiness", Readiness())
    yield
    harness.stopping.clear()


@pytest.fixture(autouse=True)
def fresh_checkpointer():
    connections.memory.cache_clear()
    yield
    connections.memory.cache_clear()


@pytest.fixture(autouse=True)
def project_keys(monkeypatch):
    monkeypatch.setattr(auth, "jwks_client", Keys)


@pytest.fixture(autouse=True)
def jev(monkeypatch):
    """The judge's one call, stubbed; it grades only with an OpenRouter key."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    stand_in = Judge()
    monkeypatch.setattr(judge, "ask", stand_in)
    return stand_in


@pytest.fixture(autouse=True)
def check_passes(monkeypatch):
    """The check passes every claim unless a test scripts it."""
    check_with(monkeypatch, passes())


REGION = "eu-west-2"


@pytest.fixture
def context_layer(monkeypatch):
    """The context layer on localhost, at UNDERCOVER_CONTEXT."""
    with serve_context_layer() as url:
        monkeypatch.setenv("UNDERCOVER_CONTEXT", url)
        yield url


@pytest.fixture
def gateway(monkeypatch, context_layer):
    """The stand-in Gateway at UNDERCOVER_GATEWAY_URL, with fake AWS credentials
    in the environment; nothing calls AWS."""
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_CONFIG_FILE", "no-aws-config")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "no-aws-credentials")
    with stand_in_gateway() as (url, recorded):
        monkeypatch.setenv("UNDERCOVER_GATEWAY_URL", url)
        yield recorded
