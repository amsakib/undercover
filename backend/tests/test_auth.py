"""Handlers sign in: every handler action needs a valid token for a known handler,
and an approval needs a handler who can sign off over the limit."""

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.db import engine
from backend.main import app
from backend.tables import handlers
from backend.tests.records import decide
from backend.tests.tokens import DANA, MARCUS, headers, token

OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

ACTIONS = [
    ("/api/dispatches/start", {"concurrency": 3, "max_claims": None}),
    (
        "/api/evaluations/start",
        {"concurrency": 3, "eval_set": "held_out", "tiny": True},
    ),
    ("/api/claims/CLM-1001/sign-off", None),
]

BAD_TOKENS = {
    "no token": {},
    "malformed": {"Authorization": "Bearer not-a-token"},
    "expired": {"Authorization": f"Bearer {token(expires_in=-60)}"},
    "wrong audience": {"Authorization": f"Bearer {token(audience='anon')}"},
    "wrong key": {"Authorization": f"Bearer {token(key=OTHER_KEY)}"},
    "unknown email": {"Authorization": f"Bearer {token('someone@example.com')}"},
}


@pytest.fixture
def held(client):
    decide(client, "CLM-1001", payout=1250.0)
    return client


@pytest.mark.parametrize("bad", BAD_TOKENS.values(), ids=BAD_TOKENS.keys())
@pytest.mark.parametrize(("path", "body"), ACTIONS)
def test_a_handler_action_needs_a_valid_sign_in(held, bad, path, body, monkeypatch):
    started = []
    monkeypatch.setattr("backend.agent_transport.send", started.append)
    response = TestClient(app).post(path, json=body, headers=bad)
    assert response.status_code == 401
    assert started == []
    claim = held.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "awaiting_signoff"


def test_dana_signs_off_as_herself(client, held):
    claim = client.post("/api/claims/CLM-1001/sign-off").json()
    assert claim["decision"]["signed_off_by"] == "HND-01"


def test_marcus_cant_sign_off_over_the_limit(held):
    response = TestClient(app).post(
        "/api/claims/CLM-1001/sign-off", headers=headers(MARCUS)
    )
    assert response.status_code == 403
    assert "sign off payouts over the limit" in response.json()["detail"]
    claim = held.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "awaiting_signoff"


def test_marcus_can_start_a_dispatch(monkeypatch):
    monkeypatch.setattr("backend.agent_transport.send", lambda payload: None)
    response = TestClient(app).post(
        "/api/dispatches/start",
        json={"concurrency": 3, "max_claims": None},
        headers=headers(MARCUS),
    )
    assert response.status_code == 202


def test_seeding_stores_each_handlers_email(client):
    client.get("/api/health")
    with engine().connect() as conn:
        rows = conn.execute(select(handlers.c.handler_id, handlers.c.email))
        emails = {row.handler_id: row.email for row in rows}
    assert emails["HND-01"] == DANA
    assert emails["HND-02"] == MARCUS


def test_me_is_the_signed_in_handler():
    dana = TestClient(app).get("/api/me", headers=headers(DANA)).json()
    assert dana["name"] == "Dana Whitfield"
    assert dana["can_approve_over_limit"] is True
    marcus = TestClient(app).get("/api/me", headers=headers(MARCUS)).json()
    assert marcus["can_approve_over_limit"] is False
    assert "sign off payouts over the limit" in marcus["approval_refused"]
    assert dana["approval_refused"] is None
    assert TestClient(app).get("/api/me").status_code == 401
