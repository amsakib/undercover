import pytest
from fastapi.testclient import TestClient

from agent import api, connections, harness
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
    monkeypatch.setattr(
        api,
        "client",
        TestClient(app, base_url="http://testserver/api", headers=headers()),
    )


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(harness, "RETRY_DELAY", 0.0)
    monkeypatch.setattr(harness, "RATE_LIMIT_DELAY", 0.0)


@pytest.fixture(autouse=True)
def no_outside_services(monkeypatch):
    for name in (
        "DATABASE_URL",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "MODEL_NAME",
        "MODEL_REQUESTS_PER_MINUTE",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def resumed(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(agent_service, "resume", calls.append)
    return calls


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
