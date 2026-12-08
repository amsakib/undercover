"""The claim agent's own API document, for a gateway to turn into its tools."""

from fastapi.testclient import TestClient

from backend.main import app
from backend.routers.agent_api import AGENT_OPERATIONS
from backend.tests.tokens import agent_headers, headers

PATH = "/api/agent/openapi.json"


def operations(document):
    return [op for path in document["paths"].values() for op in path.values()]


def test_the_document_holds_only_the_claim_agents_operations(client):
    document = client.get(PATH).json()
    found = operations(document)
    assert sorted(op["operationId"] for op in found) == sorted(AGENT_OPERATIONS)
    assert len(AGENT_OPERATIONS) == 10
    for op in found:
        assert op["summary"]
        assert "\n" not in op.get("description", "")
    assert "servers" not in document


def test_the_key_is_a_security_scheme_not_an_input(client):
    document = client.get(PATH).json()
    names = [p["name"] for op in operations(document) for p in op.get("parameters", [])]
    assert "X-API-Key" not in names
    scheme = document["components"]["securitySchemes"]["APIKeyHeader"]
    assert scheme == {"type": "apiKey", "in": "header", "name": "X-API-Key"}


def test_pay_claim_takes_the_amount(client):
    document = client.get(PATH).json()
    assert document["components"]["schemas"]["Payment"]["required"] == ["amount"]


def test_the_document_takes_the_key_or_a_handler():
    nobody = TestClient(app)
    assert nobody.get(PATH, headers=agent_headers()).status_code == 200
    assert nobody.get(PATH, headers=headers()).status_code == 200
    assert nobody.get(PATH).status_code == 401
