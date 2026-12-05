import pytest
from fastapi.testclient import TestClient

from backend import agent_service, auth
from backend.main import app
from backend.tests.tokens import Keys, headers


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))


@pytest.fixture
def client():
    return TestClient(app, headers=headers())


@pytest.fixture(autouse=True)
def no_outside_services(monkeypatch):
    for name in ("DATABASE_URL", "MODEL_NAME"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def resumed(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(agent_service, "resume", calls.append)
    return calls


@pytest.fixture(autouse=True)
def project_keys(monkeypatch):
    monkeypatch.setattr(auth, "jwks_client", Keys)
