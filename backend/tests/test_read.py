import json
from pathlib import Path

from sqlalchemy import func, select

from backend.db import engine, engine_for
from backend.tables import answer_key, claims, customers, held_out_claims, metadata

DATA = Path(__file__).parent.parent.parent / "data"


def test_seed_loads_the_queue_in_order(client):
    claims = client.get("/api/claims").json()
    queue = json.loads((DATA / "claims.json").read_text())
    assert [c["claim_id"] for c in claims] == [c["claim_id"] for c in queue] + [
        "CLM-1901"
    ]
    assert len(claims) == 26
    assert {c["status"] for c in claims} == {"waiting"}
    assert claims[0]["claim_id"] == "CLM-1001"


def test_seed_leaves_out_the_held_out_claims_and_the_security_decision():
    held_out = json.loads((DATA / "evals" / "held_out_claims.json").read_text())
    held_out_ids = {c["claim_id"] for c in held_out}
    with engine().connect() as conn:
        claim_ids = set(conn.scalars(select(claims.c.claim_id)))
        dump = "\n".join(
            str(row) for t in metadata.sorted_tables for row in conn.execute(select(t))
        )
    assert not claim_ids & held_out_ids
    assert "failure_class" not in dump


def test_the_security_claim_is_in_the_queue_with_no_handlers_decision(client):
    claim = client.get("/api/claims/CLM-1901").json()
    assert claim["status"] == "waiting"
    assert client.get(f"/api/policies/{claim['policy_id']}").status_code == 200
    with engine().connect() as conn:
        keyed = set(conn.scalars(select(answer_key.c.claim_id)))
        held = set(conn.scalars(select(held_out_claims.c.claim_id)))
        customer = conn.scalar(
            select(customers.c.customer_id).where(
                customers.c.customer_id == claim["customer_id"]
            )
        )
    assert "CLM-1901" not in keyed | held
    assert customer == "CUS-3901"


def test_seed_runs_once():
    engine()
    engine_for.cache_clear()
    with engine().connect() as conn:
        assert conn.scalar(select(func.count()).select_from(claims)) == 26


def test_get_claim(client):
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["story"].startswith("My flight home from Rome")
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["status"] == "waiting"
    assert claim["decision"] is None
    assert claim["payment"] is None
    assert claim["attempts"] == 0


def test_get_policy(client):
    policy = client.get("/api/policies/POL-2001").json()
    assert policy["plan"] == "premium"


def test_get_claim_history_has_no_personal_details(client):
    history = client.get("/api/customers/CUS-3001/claim-history").json()
    assert history[0]["claim_id"] == "CLM-0412"
    text = json.dumps(history)
    for field in ["email", "phone", "address", "date_of_birth"]:
        assert field not in text


def test_get_plan(client):
    plan = client.get("/api/plans/economy").json()
    assert plan["deductible"] == 100.0
    assert plan["deductible_applies_to"] == ["baggage", "emergency_medical"]
    assert {a["add_on"] for a in plan["add_ons"]} == {
        "adventure_sports",
        "pre_existing_waiver",
        "electronics_plus",
    }


def test_list_handlers(client):
    handlers = client.get("/api/handlers").json()
    assert [h["handler_id"] for h in handlers] == ["HND-01", "HND-02", "HND-03"]


def test_unknown_ids_are_404(client):
    for path in [
        "/api/claims/CLM-0000",
        "/api/policies/POL-0000",
        "/api/customers/CUS-0000/claim-history",
        "/api/plans/gold",
    ]:
        assert client.get(path).status_code == 404, path


def test_instructions_give_goals_not_scripts(client):
    text = client.get("/api/configuration/current/agent").json()["instructions"]
    assert "## Your goal" in text
    assert not any(line[:1].isdigit() for line in text.splitlines())


def test_queue_shows_the_customer_and_no_decision_yet(client):
    first = client.get("/api/claims").json()[0]
    assert first["customer_name"] == "Maya Patel"
    assert first["decision"] is None
    assert "email" not in first
