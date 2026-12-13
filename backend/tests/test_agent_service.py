"""What a handler is told for each outcome of asking the agent, and that a sign-off
stands whatever the outcome."""

import logging

import pytest

from backend import agent_service, agent_transport
from backend.agent_service import resume
from backend.agent_transport import AgentError, Refused, Unknown, Unreachable
from backend.tests.records import decide

SLOW = (
    "The agent didn't answer in time. Reload the page to see whether it went through."
)
OUTCOMES = [
    (Refused("A dispatch is running"), 409, "A dispatch is running"),
    (Unreachable("refused"), 503, "The agent's service is not running"),
    (AgentError("boom"), 502, "The agent answered with an error: boom"),
    (Unknown("timed out"), 504, SLOW),
]


@pytest.fixture
def sent(monkeypatch):
    """The payloads the agent was sent, all accepted."""
    payloads = []
    monkeypatch.setattr(agent_transport, "send", payloads.append)
    return payloads


def failing(monkeypatch, outcome):
    def send(payload):
        raise outcome

    monkeypatch.setattr(agent_transport, "send", send)


def test_a_resume_names_only_the_claim(sent):
    resume("CLM-1001")
    assert sent == [{"operation": "resume_claim", "claim_id": "CLM-1001"}]


@pytest.mark.parametrize("outcome", [o[0] for o in OUTCOMES])
def test_a_sign_off_stands_whatever_the_agent_answers(
    client, monkeypatch, caplog, outcome
):
    monkeypatch.setattr(agent_service, "resume", resume)
    failing(monkeypatch, outcome)
    decide(client, "CLM-1001", "approve", 1250)
    with caplog.at_level(logging.WARNING):
        signed = client.post("/api/claims/CLM-1001/sign-off")
    assert signed.status_code == 200
    assert f"The agent was not told about CLM-1001: {outcome}" in caplog.text
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["decision"]["signed_off_by"] == "HND-01"
    assert claim["payment"]["amount"] == 1250


def test_starting_a_dispatch_creates_it_and_asks_for_its_run(client, sent):
    response = client.post(
        "/api/dispatches/start", json={"concurrency": 5, "max_claims": None}
    )
    assert response.status_code == 202
    run = client.get("/api/dispatches/latest").json()
    assert sent == [{"operation": "work_run", "run_id": run["run_id"]}]
    assert (run["status"], run["concurrency"]) == ("running", 5)
    assert len(run["claims"]) == 26


@pytest.mark.parametrize(("outcome", "status", "detail"), OUTCOMES)
def test_a_handler_is_told_what_became_of_a_start(
    client, monkeypatch, outcome, status, detail
):
    failing(monkeypatch, outcome)
    response = client.post(
        "/api/dispatches/start", json={"concurrency": 5, "max_claims": None}
    )
    assert response.status_code == status
    assert response.json()["detail"] == detail


def test_n_is_from_1_to_25(client, sent):
    for n in (0, 26):
        response = client.post(
            "/api/dispatches/start", json={"concurrency": n, "max_claims": None}
        )
        assert response.status_code == 422
    assert sent == []
    assert client.get("/api/dispatches/latest").json() is None
