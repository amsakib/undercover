import logging

import httpx

from backend import agent
from backend.agent import resume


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


def test_a_sign_off_stands_when_the_agent_is_unreachable(client, monkeypatch):
    monkeypatch.setattr(agent, "resume", resume)
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:9")
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t"})
    client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": "approve",
            "payout": 1250,
            "reasons": "Covered.",
            "policy_section": "Section 5",
        },
    )
    signed = client.post("/api/claims/CLM-1001/sign-off", json={"handler_id": "HND-01"})
    assert signed.status_code == 200
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["decision"]["signed_off_by"] == "HND-01"
