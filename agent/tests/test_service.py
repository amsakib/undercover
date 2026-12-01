import threading

import httpx
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelRateLimitError

from agent import api, dispatcher, harness, service
from agent.tests.stubs import claim, decision, declines, stub, work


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


def test_startup_stops_a_running_run_then_picks_up_a_signed_off_claim(monkeypatch):
    run = api.create_dispatch(
        {"concurrency": 3, "model": "m", "reasoning_effort": "low"}
    )
    held("CLM-1004")
    sign_off("CLM-1004")
    monkeypatch.setattr(harness, "model", stub)
    with TestClient(service.app) as client:
        assert client.get("/health").json() == {"status": "ok"}
    assert api.run(run["run_id"])["status"] == "stopped"
    assert claim("CLM-1004")["status"] == "decided"


def test_startup_waits_for_the_backend(monkeypatch):
    answers = iter([False, True])
    monkeypatch.setattr(api, "backend_up", lambda: next(answers))
    monkeypatch.setattr(service.time, "sleep", lambda _: None)
    service.start_up(service.Workers())
    assert next(answers, "done") == "done"


def test_a_rate_limit_is_logged(monkeypatch, caplog):
    def limited(claim_id, run_id, keep_waiting):
        raise ModelRateLimitError("429 Too Many Requests")

    monkeypatch.setattr(harness, "work", limited)
    workers = service.Workers()
    service.resume(workers, "CLM-1004")
    assert "CLM-1004 stays in progress: 429 Too Many Requests" in caplog.text
    assert workers.resuming == set()


def test_a_dispatch_starts_at_once_and_works_the_queue(monkeypatch):
    monkeypatch.setattr(harness, "model", declines)
    with TestClient(service.app) as client:
        response = client.post("/dispatches", json={"concurrency": 5})
        assert response.status_code == 202
    run = api.request("GET", "/dispatches/latest")
    assert run["status"] == "finished"
    assert run["concurrency"] == 5
    assert run["model"] == harness.model_settings()["model"]
    assert run["summary"]["declined"] == 25
    assert {c["status"] for c in api.claims()} == {"decided"}


def test_a_second_start_is_refused_while_a_run_is_going(monkeypatch):
    started, release = threading.Event(), threading.Event()
    dispatched = []

    def slow(run, skip):
        dispatched.append(run["run_id"])
        started.set()
        release.wait(5)
        return run

    monkeypatch.setattr(dispatcher, "dispatch", slow)
    with TestClient(service.app) as client:
        assert client.post("/dispatches", json={"concurrency": 3}).status_code == 202
        started.wait(5)
        refused = client.post("/dispatches", json={"concurrency": 3})
        assert refused.status_code == 409
        assert refused.json()["detail"] == "A dispatch or evaluation is already running"
        release.set()
        service.app.state.workers.runs.submit(lambda: None).result(5)
        assert client.post("/dispatches", json={"concurrency": 3}).status_code == 202
    assert len(dispatched) == 2
    assert api.request("GET", "/dispatches/latest")["status"] == "stopped"


def test_a_run_that_fails_is_stopped_and_lets_the_next_start(monkeypatch):
    def broken(run, skip):
        raise RuntimeError("boom")

    monkeypatch.setattr(dispatcher, "dispatch", broken)
    with TestClient(service.app) as client:
        client.post("/dispatches", json={"concurrency": 3})
        service.app.state.workers.runs.submit(lambda: None).result(5)
        assert client.post("/dispatches", json={"concurrency": 3}).status_code == 202
    assert api.request("GET", "/dispatches/latest")["status"] == "stopped"


def test_a_dispatch_skips_a_claim_being_resumed(monkeypatch):
    held("CLM-1004")
    sign_off("CLM-1004")
    worked = []
    real_work = harness.work

    def recording(claim_id, run_id, keep_waiting, llm=None):
        worked.append((claim_id, run_id))
        return real_work(claim_id, run_id, keep_waiting, llm or declines())

    monkeypatch.setattr(harness, "work", recording)
    monkeypatch.setattr(service, "start_up", lambda workers: None)
    with TestClient(service.app) as client:
        workers = service.app.state.workers
        workers.resuming.add("CLM-1004")
        client.post("/dispatches", json={"concurrency": 5})
        workers.runs.submit(lambda: None).result(10)
        workers.resuming.clear()
        client.post("/claims/CLM-1004/resume")
    assert [w for w in worked if w[0] == "CLM-1004"] == [("CLM-1004", None)]
    paid = claim("CLM-1004")
    assert paid["status"] == "decided"
    assert paid["payment"]["amount"] == 1250


def test_every_operation_is_named_documented_and_has_no_optional_inputs():
    paths = TestClient(service.app).get("/openapi.json").json()["paths"]
    operations = [op for path in paths.values() for op in path.values()]
    assert len(operations) == 3
    for op in operations:
        assert op["operationId"]
        assert op["summary"] or op["description"]
        assert all(p["required"] for p in op.get("parameters", []))


def test_backend_up():
    assert api.backend_up()


def test_backend_down(monkeypatch):
    monkeypatch.setattr(api, "client", httpx.Client(base_url="http://127.0.0.1:9"))
    assert not api.backend_up()
