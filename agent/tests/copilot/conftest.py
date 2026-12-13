import pytest

from agent.copilot import entrypoint
from agent.readiness import Readiness
from agent.tests.copilot.playing import reach_the_copilot
from backend import agent_transport
from backend.tests.copilot import as_dana, as_marcus


@pytest.fixture(autouse=True)
def the_copilots_app(monkeypatch):
    """Our app reaches the Copilot's app in this process, and each test's first
    request gets it ready."""
    ready = Readiness(entrypoint.readiness.credentials)
    monkeypatch.setattr(entrypoint, "readiness", ready)
    reach_the_copilot(monkeypatch)


@pytest.fixture(autouse=True)
def claim_agent(monkeypatch):
    """The payloads the claim agent is sent, which it never works."""
    sent = []
    monkeypatch.setattr(agent_transport, "send", sent.append)
    return sent


@pytest.fixture
def dana():
    return as_dana()


@pytest.fixture
def marcus():
    return as_marcus()
