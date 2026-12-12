import logging

import httpx
import pytest

from backend import agent_service
from backend.agent_service import resume
from backend.tests.records import decide


def test_resume_calls_the_agents_service(monkeypatch):
    calls = []
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://agent.test")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, timeout: (
            calls.append(url) or httpx.Response(202, request=httpx.Request("POST", url))
        ),
    )
    resume("CLM-1001")
    assert calls == ["http://agent.test/claims/CLM-1001/resume"]


def test_an_unreachable_agent_is_logged_not_raised(monkeypatch, caplog):
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:9")
    with caplog.at_level(logging.WARNING):
        resume("CLM-1001")
    assert "CLM-1001" in caplog.text


def refuses(url, **kwargs):
    raise httpx.ConnectError("refused")


def times_out(url, **kwargs):
    raise httpx.ReadTimeout("timed out")


@pytest.mark.parametrize("post", [refuses, times_out])
def test_a_sign_off_stands_when_the_agent_doesnt_answer(
    client, monkeypatch, caplog, post
):
    monkeypatch.setattr(agent_service, "resume", resume)
    monkeypatch.setattr(httpx, "post", post)
    decide(client, "CLM-1001", "approve", 1250)
    with caplog.at_level(logging.WARNING):
        signed = client.post("/api/claims/CLM-1001/sign-off")
    assert signed.status_code == 200
    assert "The agent was not told about CLM-1001" in caplog.text
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["decision"]["signed_off_by"] == "HND-01"
    assert claim["payment"]["amount"] == 1250


def answering(monkeypatch, status, detail="accepted"):
    calls = []

    def post(url, json, timeout):
        calls.append((url, json))
        request = httpx.Request("POST", url)
        return httpx.Response(status, json={"detail": detail}, request=request)

    monkeypatch.setenv("UNDERCOVER_AGENT", "http://agent.test")
    monkeypatch.setattr(httpx, "post", post)
    return calls


def test_starting_a_dispatch_passes_n_to_the_service(client, monkeypatch):
    calls = answering(monkeypatch, 202)
    response = client.post("/api/dispatches/start", json={"concurrency": 5})
    assert response.status_code == 202
    assert calls == [("http://agent.test/dispatches", {"concurrency": 5})]
    assert client.get("/api/dispatches/latest").json() is None


def test_the_services_refusal_comes_back(client, monkeypatch):
    answering(monkeypatch, 409, "A dispatch or evaluation is already running")
    response = client.post("/api/dispatches/start", json={"concurrency": 5})
    assert response.status_code == 409
    assert response.json()["detail"] == "A dispatch or evaluation is already running"


def test_a_service_that_is_not_running_is_a_503(client, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:9")
    response = client.post("/api/dispatches/start", json={"concurrency": 5})
    assert response.status_code == 503
    assert response.json()["detail"] == "The agent's service is not running"


def test_n_is_from_1_to_25(client, monkeypatch):
    calls = answering(monkeypatch, 202)
    for n in (0, 26):
        response = client.post("/api/dispatches/start", json={"concurrency": n})
        assert response.status_code == 422
    assert calls == []
