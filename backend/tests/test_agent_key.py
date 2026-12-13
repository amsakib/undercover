"""The agent's side sends UNDERCOVER_API_KEY in X-API-Key: what only the agent does
needs the key, what both do needs the key or a handler, and a handler's actions
never take the key in a handler's place."""

import secrets

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from backend import auth
from backend.main import app
from backend.tests.records import record
from backend.tests.tokens import agent_headers, headers

DECISION = record("decline", 0)

HANDLER_ACTIONS = [
    ("/api/claims/CLM-1001/sign-off", None),
    ("/api/claims/CLM-1001/send-back", {"note": "Look again."}),
    ("/api/dispatches/start", {"concurrency": 3, "max_claims": None}),
    (
        "/api/evaluations/start",
        {"concurrency": 3, "eval_set": "held_out", "tiny": True},
    ),
    ("/api/rounds/start", None),
    ("/api/rounds/1/approve", None),
    ("/api/settings", {"spending_limit": 0.75}),
    ("/api/claims/CLM-1001/stop", None),
    ("/api/claims/CLM-1001/resume", None),
    ("/api/dispatches/1/stop", None),
    ("/api/dispatches/1/resume", None),
]

GUARDS = {auth.agent_key, auth.agent_or_handler, auth.signed_in, auth.approver}


def start(claim_id="CLM-1001"):
    TestClient(app, headers=agent_headers()).post(
        f"/api/claims/{claim_id}/start", json={"thread_id": f"{claim_id}-t"}
    )


def test_an_agent_route_needs_the_right_key(client):
    start()
    nobody = TestClient(app)
    path = "/api/claims/CLM-1001/decision"
    assert nobody.post(path, json=DECISION).status_code == 401
    wrong = nobody.post(path, json=DECISION, headers=agent_headers("wrong"))
    assert wrong.status_code == 401
    right = nobody.post(path, json=DECISION, headers=agent_headers())
    assert right.json()["decision"]["decision"] == "decline"


def test_an_agent_route_refuses_a_handler_without_the_key():
    start()
    response = TestClient(app).post(
        "/api/claims/CLM-1001/decision", json=DECISION, headers=headers()
    )
    assert response.status_code == 401


def test_a_shared_read_takes_the_key_or_a_handler():
    nobody = TestClient(app)
    path = "/api/claims/CLM-1001"
    assert nobody.get(path, headers=agent_headers()).status_code == 200
    assert nobody.get(path, headers=headers()).status_code == 200
    assert nobody.get(path).status_code == 401


@pytest.mark.parametrize(("path", "body"), HANDLER_ACTIONS)
def test_the_key_never_stands_in_for_a_handler(client, path, body, monkeypatch):
    started = []
    monkeypatch.setattr("backend.agent_transport.send", started.append)
    before = client.get("/api/settings").json()
    response = TestClient(app).post(path, json=body, headers=agent_headers())
    assert response.status_code == 401
    assert started == []
    assert client.get("/api/settings").json() == before
    assert client.get("/api/claims/CLM-1001").json()["status"] == "waiting"


def test_with_no_key_set_every_key_is_refused(client, monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    nobody = TestClient(app)
    for key in ("", "anything"):
        response = nobody.post(
            "/api/claims/CLM-1001/start",
            json={"thread_id": "t"},
            headers=agent_headers(key),
        )
        assert response.status_code == 401
    assert nobody.get("/api/claims", headers=headers()).status_code == 200


def test_the_key_is_compared_in_constant_time(monkeypatch):
    compared = []
    compare_digest = secrets.compare_digest

    def compare(a, b):
        compared.append((a, b))
        return compare_digest(a, b)

    monkeypatch.setattr(auth.secrets, "compare_digest", compare)
    TestClient(app).get("/api/claims", headers=agent_headers())
    assert len(compared) == 1


def test_health_needs_nothing():
    assert TestClient(app).get("/api/health").status_code == 200


def calls(dependant):
    return {dependant.call} | {c for d in dependant.dependencies for c in calls(d)}


def test_every_route_but_health_is_guarded():
    routes = [
        r
        for r in iter_route_contexts(app.routes)
        if isinstance(r.original_route, APIRoute)
    ]
    assert len(routes) > 50
    open_routes = [r.operation_id for r in routes if not calls(r.dependant) & GUARDS]
    assert open_routes == ["health"]
