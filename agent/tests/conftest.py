import pytest
from fastapi.testclient import TestClient

from agent import api, harness
from backend import agent as backend_agent
from backend.main import app


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))


@pytest.fixture(autouse=True)
def local_backend(monkeypatch):
    monkeypatch.setattr(
        api, "client", TestClient(app, base_url="http://testserver/api")
    )


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(harness, "RETRY_DELAY", 0.0)
    monkeypatch.setattr(harness, "RATE_LIMIT_DELAY", 0.0)


@pytest.fixture(autouse=True)
def no_outside_services(monkeypatch):
    for name in ("DATABASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def resumed(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(backend_agent, "resume", calls.append)
    return calls


@pytest.fixture(autouse=True)
def fresh_checkpointer():
    harness.checkpointer.cache_clear()
    yield
    harness.checkpointer.cache_clear()
