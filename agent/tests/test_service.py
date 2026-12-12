import threading

import httpx
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelRateLimitError

from agent import api, dispatcher, harness, service
from agent.tests.stubs import (
    approval,
    claim,
    declines,
    new_dispatch,
    on_model,
    sign_off,
    steps,
    stub,
    work,
)


def held(claim_id):
    work(claim_id, stub(*approval(1250)))


def test_a_signed_off_claim_is_resumed_once(monkeypatch):
    held("CLM-1004")
    sign_off("CLM-1004")
    on_model(monkeypatch, stub)
    with TestClient(service.app) as client:
        assert client.post("/claims/CLM-1004/resume").status_code == 202
    with TestClient(service.app) as client:
        again = client.post("/claims/CLM-1004/resume")
    assert again.status_code == 409
    assert again.json()["detail"] == "CLM-1004 isn't paused"
    assert claim("CLM-1004")["status"] == "decided"


def test_a_resume_is_refused_before_a_handler_answers(monkeypatch):
    held("CLM-1004")
    on_model(monkeypatch, stub)
    with TestClient(service.app) as client:
        refused = client.post("/claims/CLM-1004/resume")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "CLM-1004 is awaiting_signoff, so it can't be resumed"
    )
    assert claim("CLM-1004")["status"] == "awaiting_signoff"


def test_resumes_run_at_once_beside_a_dispatch(monkeypatch):
    together = threading.Barrier(3, timeout=5)
    for claim_id in ("CLM-1004", "CLM-1005"):
        held(claim_id)
        sign_off(claim_id)
    on_model(monkeypatch, stub)
    resume = harness.resume

    def meeting(work):
        together.wait()
        return resume(work)

    monkeypatch.setattr(harness, "resume", meeting)
    monkeypatch.setattr(dispatcher, "dispatch", lambda run: together.wait())
    with TestClient(service.app) as client:
        assert client.post("/dispatches", json={"concurrency": 3}).status_code == 202
        for claim_id in ("CLM-1004", "CLM-1005"):
            assert client.post(f"/claims/{claim_id}/resume").status_code == 202
    assert not together.broken
    for claim_id in ("CLM-1004", "CLM-1005"):
        texts = [s["text"] for s in steps(claim_id)]
        assert texts[-1] == "Signed off and paid by the handler."


def test_startup_stops_a_run_left_running():
    run = new_dispatch()
    with TestClient(service.app) as client:
        assert client.get("/health").json() == {"status": "ok"}
    assert api.run(run["run_id"])["status"] == "stopped"


def test_startup_waits_for_the_backend(monkeypatch):
    answers = iter([False, True])
    monkeypatch.setattr(api, "backend_up", lambda: next(answers))
    monkeypatch.setattr(service.time, "sleep", lambda _: None)
    service.start_up()
    assert next(answers, "done") == "done"


def test_a_rate_limit_is_logged(monkeypatch, caplog):
    def limited(work):
        raise ModelRateLimitError("429 Too Many Requests")

    held("CLM-1004")
    sign_off("CLM-1004")
    monkeypatch.setattr(harness, "resume", limited)
    service.resume(harness.paused_work("CLM-1004", stub()))
    assert "CLM-1004 stays in progress: 429 Too Many Requests" in caplog.text


def test_a_dispatch_starts_at_once_and_works_the_queue(monkeypatch):
    on_model(monkeypatch, declines)
    with TestClient(service.app) as client:
        response = client.post("/dispatches", json={"concurrency": 5})
        assert response.status_code == 202
    run = api.request("GET", "/dispatches/latest")
    assert run["status"] == "finished"
    assert run["concurrency"] == 5
    assert run["model"] == "openai/gpt-6-luna"
    assert run["version"] == 1
    assert run["summary"]["declined"] == 26
    assert {c["status"] for c in api.claims()} == {"decided"}


def test_a_second_start_is_refused_while_a_run_is_going(monkeypatch):
    started, release = threading.Event(), threading.Event()
    dispatched = []

    def slow(run):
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
        assert refused.json()["detail"] == "A dispatch is running"
        release.set()
        service.app.state.workers.runs.submit(lambda: None).result(5)
        assert client.post("/dispatches", json={"concurrency": 3}).status_code == 202
    assert len(dispatched) == 2
    assert api.request("GET", "/dispatches/latest")["status"] == "stopped"


def test_a_run_that_fails_is_stopped_and_lets_the_next_start(monkeypatch):
    def broken(run):
        raise RuntimeError("boom")

    monkeypatch.setattr(dispatcher, "dispatch", broken)
    with TestClient(service.app) as client:
        client.post("/dispatches", json={"concurrency": 3})
        service.app.state.workers.runs.submit(lambda: None).result(5)
        assert client.post("/dispatches", json={"concurrency": 3}).status_code == 202
    assert api.request("GET", "/dispatches/latest")["status"] == "stopped"


def test_every_operation_is_named_documented_and_has_no_optional_inputs():
    paths = TestClient(service.app).get("/openapi.json").json()["paths"]
    operations = [op for path in paths.values() for op in path.values()]
    assert len(operations) == 6
    for op in operations:
        assert op["operationId"]
        assert op["summary"] or op["description"]
        assert all(p["required"] for p in op.get("parameters", []))


def test_backend_up():
    assert api.backend_up()


def test_backend_down(monkeypatch):
    client = httpx.Client(base_url="http://127.0.0.1:9")
    monkeypatch.setattr(api, "backend", lambda: client)
    assert not api.backend_up()
