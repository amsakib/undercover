"""What each operation accepts and refuses, and the work it starts."""

import logging
import threading

import httpx
from langchain_core.exceptions import ModelRateLimitError

from agent import api, dispatcher, harness
from agent.entrypoint import app
from agent.tests.serving import agent, ask, work_ended
from agent.tests.stubs import (
    approval,
    call,
    claim,
    declines,
    on_model,
    sign_off,
    steps,
    stub,
    work,
)

ACCEPTED = {"accepted": True}


def held(claim_id):
    work(claim_id, stub(*approval(1250)))


def test_a_signed_off_claim_is_resumed_once(monkeypatch):
    held("CLM-1004")
    sign_off("CLM-1004")
    on_model(monkeypatch, stub)
    assert ask("resume_claim", claim_id="CLM-1004") == ACCEPTED
    work_ended()
    assert ask("resume_claim", claim_id="CLM-1004") == {
        "refused": "CLM-1004 isn't paused"
    }
    assert claim("CLM-1004")["status"] == "decided"


def test_a_resume_is_refused_before_a_handler_answers(monkeypatch):
    held("CLM-1004")
    on_model(monkeypatch, stub)
    assert ask("resume_claim", claim_id="CLM-1004") == {
        "refused": "CLM-1004 is awaiting_signoff, so it can't be resumed"
    }
    assert claim("CLM-1004")["status"] == "awaiting_signoff"


def test_a_resume_of_no_such_claim_is_refused():
    refused = ask("resume_claim", claim_id="CLM-9999")["refused"]
    assert refused.startswith("Refused (404)")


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

    def dispatch(run):
        together.wait()
        return run

    monkeypatch.setattr(harness, "resume", meeting)
    monkeypatch.setattr(dispatcher, "dispatch", dispatch)
    assert ask("start_dispatch", concurrency=3) == ACCEPTED
    for claim_id in ("CLM-1004", "CLM-1005"):
        assert ask("resume_claim", claim_id=claim_id) == ACCEPTED
    work_ended()
    assert not together.broken
    for claim_id in ("CLM-1004", "CLM-1005"):
        texts = [s["text"] for s in steps(claim_id)]
        assert texts[-1] == "Signed off and paid by the handler."


def test_a_rate_limit_leaves_the_resumed_claim_in_progress(monkeypatch, caplog):
    def limited(work):
        raise ModelRateLimitError("429 Too Many Requests")

    held("CLM-1004")
    sign_off("CLM-1004")
    on_model(monkeypatch, stub)
    monkeypatch.setattr(harness, "resume", limited)
    with caplog.at_level(logging.INFO, app.logger.name):
        assert ask("resume_claim", claim_id="CLM-1004") == ACCEPTED
        work_ended()
    assert "it stays in progress: 429 Too Many Requests" in caplog.text


def test_a_dispatch_starts_at_once_and_works_the_queue(monkeypatch):
    on_model(monkeypatch, declines)
    assert ask("start_dispatch", concurrency=5) == ACCEPTED
    work_ended()
    run = api.request("GET", "/dispatches/latest")
    assert run["status"] == "finished"
    assert run["concurrency"] == 5
    assert run["model"] == "openai/gpt-6-luna"
    assert run["version"] == 1
    assert run["summary"]["declined"] == 26
    assert {c["status"] for c in api.claims()} == {"decided"}


def test_a_second_start_is_refused_while_a_run_is_going(monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow(run):
        started.set()
        release.wait(5)
        return run

    monkeypatch.setattr(dispatcher, "dispatch", slow)
    assert ask("start_dispatch", concurrency=3) == ACCEPTED
    started.wait(5)
    busy = {"refused": "A dispatch is running"}
    assert ask("start_dispatch", concurrency=3) == busy
    assert ask("start_round", handler_id="HND-01") == busy
    release.set()
    work_ended()
    assert ask("start_dispatch", concurrency=3) == ACCEPTED
    work_ended()
    assert api.request("GET", "/dispatches/latest")["status"] == "stopped"


def test_a_run_that_fails_is_stopped_and_lets_the_next_start(monkeypatch):
    def broken(run):
        raise RuntimeError("boom")

    monkeypatch.setattr(dispatcher, "dispatch", broken)
    for _ in range(2):
        assert ask("start_dispatch", concurrency=3) == ACCEPTED
        work_ended()
    assert api.request("GET", "/dispatches/latest")["status"] == "stopped"


def test_a_decision_on_no_proposal_is_refused_and_lets_the_next_start(monkeypatch):
    answer = {"decision": "approve", "reason": "", "handler_id": "HND-01"}
    refused = ask("decide_proposal", round_id=7, **answer)["refused"]
    assert refused.startswith("Refused (404)")
    monkeypatch.setattr(dispatcher, "dispatch", lambda run: run)
    assert ask("start_dispatch", concurrency=3) == ACCEPTED
    work_ended()


def test_a_claim_cut_off_as_the_agent_stops_stays_in_progress(monkeypatch):
    def stops(messages):
        with agent():
            pass
        raise RuntimeError("cannot schedule new futures after interpreter shutdown")

    line = work("CLM-1001", stub(call("get_claim"), stops))
    assert line == "CLM-1001 stays in progress, since the agent is stopping"
    left = claim("CLM-1001")
    assert left["status"] == "in_progress"
    assert left["attempts"] == 0
    harness.stopping.clear()
    work("CLM-1001", declines())
    carried_on = claim("CLM-1001")
    assert carried_on["status"] == "decided"
    assert carried_on["attempts"] == 0
    assert carried_on["thread_id"] == left["thread_id"]


def test_backend_up():
    assert api.backend_up()


def test_backend_down(monkeypatch):
    client = httpx.Client(base_url="http://127.0.0.1:9")
    monkeypatch.setattr(api, "backend", lambda: client)
    assert not api.backend_up()
