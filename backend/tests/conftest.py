import pytest
from fastapi.testclient import TestClient

from backend import agent_service
from backend.main import app


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def no_outside_services(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)


@pytest.fixture(autouse=True)
def resumed(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(agent_service, "resume", calls.append)
    return calls
