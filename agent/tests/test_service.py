import httpx
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelRateLimitError

from agent import api, harness, service
from agent.tests.stubs import claim, decision, stub, work


def held(claim_id):
    work(claim_id, stub(decision("approve", 1250)))


def sign_off(claim_id):
    api.request("POST", f"/claims/{claim_id}/sign-off", json={"handler_id": "HND-02"})


def test_resume_pays_a_signed_off_claim_once(monkeypatch):
    held("CLM-1004")
    sign_off("CLM-1004")
    monkeypatch.setattr(harness, "model", stub)
    with TestClient(service.app) as client:
        response = client.post("/claims/CLM-1004/resume")
        assert response.status_code == 202
        client.post("/claims/CLM-1004/resume")
    result = claim("CLM-1004")
    assert result["status"] == "decided"
    assert result["payment"]["signed_off_by"] == "HND-02"


def test_resume_leaves_a_claim_waiting_for_sign_off(monkeypatch):
    held("CLM-1004")
    monkeypatch.setattr(harness, "model", stub)
    with TestClient(service.app) as client:
        assert client.post("/claims/CLM-1004/resume").status_code == 202
    assert claim("CLM-1004")["status"] == "awaiting_signoff"


def test_startup_picks_up_a_claim_signed_off_while_it_was_down(monkeypatch):
    held("CLM-1004")
    sign_off("CLM-1004")
    monkeypatch.setattr(harness, "model", stub)
    with TestClient(service.app) as client:
        assert client.get("/health").json() == {"status": "ok"}
    assert claim("CLM-1004")["status"] == "decided"


def test_startup_waits_for_the_backend(monkeypatch):
    answers = iter([False, True])
    monkeypatch.setattr(api, "backend_up", lambda: next(answers))
    monkeypatch.setattr(service.time, "sleep", lambda _: None)
    service.pick_up_signed_off()
    assert next(answers, "done") == "done"


def test_a_rate_limit_is_logged(monkeypatch, caplog):
    def limited(claim_id, run_id, keep_waiting):
        raise ModelRateLimitError("429 Too Many Requests")

    monkeypatch.setattr(harness, "work", limited)
    service.resume("CLM-1004")
    assert "CLM-1004 stays in progress: 429 Too Many Requests" in caplog.text


def test_every_operation_is_named_documented_and_has_no_optional_inputs():
    paths = TestClient(service.app).get("/openapi.json").json()["paths"]
    operations = [op for path in paths.values() for op in path.values()]
    assert len(operations) == 2
    for op in operations:
        assert op["operationId"]
        assert op["summary"] or op["description"]
        assert all(p["required"] for p in op.get("parameters", []))


def test_backend_up():
    assert api.backend_up()


def test_backend_down(monkeypatch):
    monkeypatch.setattr(api, "client", httpx.Client(base_url="http://127.0.0.1:9"))
    assert not api.backend_up()
