"""Getting ready on the first request: the credentials from a stand-in Identity on
Runtime, the key, the pool, and trying again after a failure."""

import os
import random
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent import api, connections, improver_api, readiness
from agent.tests.serving import KEY, agent, ask
from agent.tests.stubs import new_dispatch

CREDENTIALS = {
    "OPENROUTER_API_KEY": "undercover-openrouter",
    "UNDERCOVER_API_KEY": "undercover-key",
}


class Identity:
    """Stands in for AgentCore Identity's decorator, recording what it fetched."""

    def __init__(self):
        self.fetched = []
        self.down = False

    def __call__(self, *, provider_name):
        def decorate(function):
            def wrapped():
                if self.down:
                    raise RuntimeError("Identity is down")
                self.fetched.append(provider_name)
                return function(api_key=f"value of {provider_name}")

            return wrapped

        return decorate


@pytest.fixture
def identity(monkeypatch):
    found = Identity()
    monkeypatch.setattr(readiness, "requires_api_key", found)
    return found


@pytest.fixture
def runtime(identity, monkeypatch):
    """The agent on Runtime, with its credentials' providers and no values."""
    for setting, provider in CREDENTIALS.items():
        monkeypatch.setenv(setting, "unset")
        monkeypatch.delenv(setting)
        monkeypatch.setenv(f"AGENTCORE_CREDENTIAL_{setting}_NAME", provider)
    monkeypatch.setattr(api, "backend_up", lambda: False)
    return identity


def healthy(headers=None):
    return agent().post("/invocations", json={"operation": "health"}, headers=headers)


def test_the_first_requests_fetch_each_credential_once(runtime):
    with ThreadPoolExecutor(5) as pool:
        answers = [f.result() for f in [pool.submit(healthy) for _ in range(5)]]
    assert [a.json() for a in answers] == [{"healthy": True}] * 5
    assert sorted(runtime.fetched) == sorted(CREDENTIALS.values())
    for setting, provider in CREDENTIALS.items():
        assert os.environ[setting] == f"value of {provider}"


def test_runtime_reseeds_the_random_numbers_of_its_snapshot(runtime, monkeypatch):
    seeded = []
    monkeypatch.setattr(random, "seed", lambda: seeded.append(True))
    for _ in range(2):
        assert healthy().status_code == 200
    assert seeded == [True]


def test_a_failure_to_get_ready_is_answered_and_the_next_request_tries_again(runtime):
    runtime.down = True
    failed = healthy()
    assert failed.status_code == 500
    assert failed.json() == {"error": "Identity is down"}
    runtime.down = False
    assert healthy().json() == {"healthy": True}


def test_on_runtime_a_request_needs_no_key(runtime):
    payload = {"operation": "resume_claim", "claim_id": "CLM-1001", "note": "Pay"}
    response = agent().post("/invocations", json=payload)
    assert response.status_code == 400


def test_off_runtime_identity_is_never_called(identity):
    identity.down = True
    assert healthy().json() == {"healthy": True}
    assert identity.fetched == []


def test_the_agent_isnt_ready_without_its_key(monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    failed = healthy()
    assert failed.status_code == 500
    assert failed.json() == {"error": "UNDERCOVER_API_KEY is missing"}


class Pool:
    """Stands in for the checkpoint pool, which can't be opened."""

    closed = False

    def open(self, wait, timeout):
        assert wait
        assert timeout < 10
        raise TimeoutError("pool initialization incomplete")

    def close(self):
        self.closed = True


def test_a_pool_that_cant_open_is_closed_and_tried_again(monkeypatch):
    built = []

    def build(url):
        built.append(Pool())
        return built[-1]

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@127.0.0.1:9/db")
    monkeypatch.setattr(connections, "build_pool", build)
    for _ in range(2):
        failed = healthy()
        assert failed.status_code == 500
        assert "pool initialization incomplete" in failed.json()["error"]
    assert [pool.closed for pool in built] == [True, True]


def test_getting_ready_stops_what_was_left_working():
    run = new_dispatch()
    created = improver_api.create_round("HND-01")
    improver_api.record_stage(created["round_id"], "evaluating", 2)
    assert ask("health") == {"healthy": True}
    assert api.run(run["run_id"])["status"] == "stopped"
    assert api.request("GET", "/rounds")[0]["stage"] == "stopped"
    later = new_dispatch()
    assert agent().post("/invocations", json={"operation": "health"}, headers=KEY)
    assert api.run(later["run_id"])["status"] == "running"
