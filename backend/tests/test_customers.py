"""Finding a customer by name, and one in full."""

from backend.tests.records import decide, new_evaluation


def names(client, part):
    found = client.get("/api/customers", params={"name": part}).json()
    return [customer["name"] for customer in found]


def test_a_customer_is_found_by_part_of_their_name_in_any_case(client):
    for part in ("Maya Patel", "maya", "PATEL", "aya pa", " maya "):
        assert names(client, part) == ["Maya Patel"], part
    assert names(client, "nobody") == []
    assert names(client, "%") == []


def test_finding_customers_needs_a_name(client):
    assert client.get("/api/customers").status_code == 422


def test_a_customer_in_full(client):
    decide(client, "CLM-1001", "decline", 0)
    new_evaluation("evaluation", tiny=False)
    customer = client.get("/api/customers/CUS-3001").json()
    assert (customer["name"], customer["customer_since"]) == (
        "Maya Patel",
        "2023-04-11",
    )
    assert "POL-2001" in [p["policy_id"] for p in customer["policies"]]
    assert {p["customer_id"] for p in customer["policies"]} == {"CUS-3001"}
    assert customer["previous_claims"][0]["claim_id"] == "CLM-0412"
    queue = client.get("/api/claims").json()
    theirs = [c for c in queue if c["customer_name"] == "Maya Patel"]
    assert customer["claims"] == theirs
    assert theirs[0]["decision"] == {"decision": "decline", "payout": 0.0}


def test_a_customer_we_dont_have(client):
    assert client.get("/api/customers/CUS-9999").status_code == 404
