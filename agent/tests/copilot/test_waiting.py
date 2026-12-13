"""Waiting for the agent's work in code, and what it says about how the work went."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent.copilot import api, waiting
from agent.tests.copilot.playing import (
    Clock,
    asked,
    finish,
    scripted,
    stop,
    tool_answers,
)
from agent.tests.stubs import COST, call
from backend.main import app
from backend.routers.claims import MAX_ATTEMPTS
from backend.tests import records
from backend.tests.tokens import agent_headers, headers

DONE = AIMessage(content="Done.")


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def agents():
    return TestClient(app, headers=headers() | agent_headers())


def waited(handler, monkeypatch, *calls):
    """Have the model make each call in turn, and return the turn with what each
    gave."""
    seen = []

    def reads(messages):
        seen.extend(tool_answers(messages))
        return DONE

    scripted(monkeypatch, *calls, reads)
    _, turn = asked(handler, "Work the queue and tell me what needs me.")
    return turn, seen


def wait_for(run_id, n="w"):
    return call("wait_for_run", {"run_id": run_id}, n)


def test_it_waits_on_the_run_its_given_with_no_model_call(
    dana, monkeypatch, clock, agents
):
    first = records.new_dispatch()["run_id"]
    latest = records.new_dispatch()["run_id"]
    finish(agents, latest)
    clock.then = {4: lambda: finish(agents, first)}
    turn, (text,) = waited(dana, monkeypatch, wait_for(first))
    assert clock.sleeps == [waiting.CHECK_EVERY] * 4
    assert (json.loads(text)["run_id"], json.loads(text)["status"]) == (
        first,
        "finished",
    )
    assert (turn["model_calls"], turn["cost"]) == (2, pytest.approx(2 * COST))


def test_it_carries_on_through_a_check_that_fails(dana, monkeypatch, clock, agents):
    run_id = records.new_dispatch()["run_id"]
    check, failures = api.run, [httpx.ReadTimeout("slow"), api.api.Refused("503")]

    def fails_twice(sign_in, asked_for):
        if clock.sleeps and failures:
            raise failures.pop()
        return check(sign_in, asked_for)

    monkeypatch.setattr(api, "run", fails_twice)
    clock.then = {4: lambda: finish(agents, run_id)}
    _, (text,) = waited(dana, monkeypatch, wait_for(run_id))
    assert failures == []
    assert json.loads(text)["status"] == "finished"


def test_a_run_there_isnt_is_refused_at_once(dana, monkeypatch, clock):
    turn, (text,) = waited(dana, monkeypatch, wait_for(99))
    assert (turn["steps"][0]["status"], text) == ("refused", "No run 99")
    assert clock.sleeps == []


def test_after_a_dispatch_it_says_what_needs_a_handler(
    dana, monkeypatch, clock, agents
):
    run_id = records.new_dispatch()["run_id"]
    records.decide(agents, "CLM-1008", payout=2240.0)
    records.decide(agents, "CLM-1002", "refer", 0)
    for _ in range(MAX_ATTEMPTS):
        agents.post("/api/claims/CLM-1004/start", json={"thread_id": "t"})
        agents.post("/api/claims/CLM-1004/release", json={"reason": "It failed."})
    records.decide(agents, "CLM-1003", payout=1250.0)
    agents.post("/api/claims/CLM-1003/send-back", json={"note": "Look again."})
    finish(agents, run_id)
    _, (text,) = waited(dana, monkeypatch, wait_for(run_id))
    needs = json.loads(text)["needs_a_handler"]
    assert [(c["claim_id"], c["payout"]) for c in needs["held_for_sign_off"]] == [
        ("CLM-1008", 2240.0)
    ]
    assert [c["claim_id"] for c in needs["referred"]] == ["CLM-1002"]
    assert [c["claim_id"] for c in needs["left_for_a_handler"]] == ["CLM-1004"]
    assert [c["claim_id"] for c in needs["sent_back_not_worked_yet"]] == ["CLM-1003"]


def test_after_an_evaluation_it_gives_its_measures(dana, monkeypatch, clock, agents):
    run_id = records.new_evaluation()["run_id"]
    finish(agents, run_id)
    _, (text,) = waited(dana, monkeypatch, wait_for(run_id))
    measures = dana.get("/api/evaluations").json()[0]["measures"]
    assert json.loads(text)["measures"] == measures
    assert "handler" not in text


def test_all_waiting_ends_by_the_turns_18th_minute(dana, monkeypatch, clock):
    run_id = records.new_dispatch()["run_id"]
    waits = [wait_for(run_id, str(n)) for n in range(3)]
    turn, texts = waited(dana, monkeypatch, *waits)
    assert [s["status"] for s in turn["steps"]] == ["done"] * 3
    for text in texts:
        assert text.startswith(f"Run {run_id} is still going")
        assert "Claims page" in text
    assert clock.now - 1000.0 == waiting.ALL_WAITING_ENDS


def test_one_wait_lasts_fifteen_minutes(dana, monkeypatch, clock):
    run_id = records.new_dispatch()["run_id"]
    waited(dana, monkeypatch, wait_for(run_id))
    assert sum(clock.sleeps) == waiting.LONGEST_WAIT


def test_a_stopped_run_says_why(dana, monkeypatch, clock):
    run_id = records.new_dispatch()["run_id"]
    clock.then = {1: lambda: stop(run_id, "The agent stopped answering")}
    _, (text,) = waited(dana, monkeypatch, wait_for(run_id))
    assert json.loads(text)["status"] == "stopped"
    assert json.loads(text)["stop_reason"] == "The agent stopped answering"
