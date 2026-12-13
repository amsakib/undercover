"""What each operation accepts and refuses, and the work it starts."""

import logging
import threading

import pytest
from langchain_core.exceptions import ModelRateLimitError

from agent import api, dispatcher, harness, heartbeat, improver, improver_api
from agent.entrypoint import app
from agent.tests.serving import agent, ask, work_ended
from agent.tests.stubs import (
    approval,
    call,
    claim,
    declines,
    new_dispatch,
    on_model,
    sign_off,
    steps,
    stub,
    work,
)
from backend import agent_transport
from backend.tests.records import new_round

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
    assert ask("work_run", run_id=new_dispatch()["run_id"]) == ACCEPTED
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
    run_id = new_dispatch(concurrency=5)["run_id"]
    assert ask("work_run", run_id=run_id) == ACCEPTED
    work_ended()
    run = api.run(run_id)
    assert run["status"] == "finished"
    assert run["concurrency"] == 5
    assert run["model"] == "openai/gpt-6-luna"
    assert run["version"] == 1
    assert run["summary"]["declined"] == 26
    assert {c["status"] for c in api.claims()} == {"decided"}


def test_a_run_that_fails_stops_only_itself(monkeypatch):
    failing, going = new_dispatch([])["run_id"], new_dispatch([])["run_id"]
    failed, finish_run = threading.Event(), api.finish_run

    def finish(run_id):
        if run_id == failing:
            raise RuntimeError("boom")
        assert failed.wait(5)
        return finish_run(run_id)

    monkeypatch.setattr(api, "finish_run", finish)
    assert ask("work_run", run_id=going) == ACCEPTED
    assert ask("work_run", run_id=failing) == ACCEPTED
    while api.run(failing)["status"] == "running":
        assert api.run(going)["status"] == "running"
    failed.set()
    work_ended()
    stopped = api.run(failing)
    assert (stopped["status"], stopped["stop_reason"]) == (
        "stopped",
        "RuntimeError: boom",
    )
    assert api.run(going)["status"] == "finished"


def reviewed_round(monkeypatch):
    """A round whose proposal was just reviewed, and the review's id."""
    round_id = new_round()
    recipe = {"kind": "recipe", "recipe": "One thing.", "reason": "Smaller steps."}
    improver_api.record_proposal(round_id, recipe)
    sent = []
    with monkeypatch.context() as patch:
        patch.setattr(agent_transport, "send", sent.append)
        api.request("POST", f"/rounds/{round_id}/approve")
    return sent[0]


def test_a_run_that_isnt_running_is_refused():
    run_id = new_dispatch()["run_id"]
    api.finish_run(run_id)
    assert ask("work_run", run_id=run_id) == {"refused": f"Run {run_id} is finished"}
    refused = ask("work_run", run_id=99)["refused"]
    assert refused.startswith("Refused (404)")


def test_a_round_that_isnt_open_is_refused(monkeypatch):
    payload = reviewed_round(monkeypatch)
    round_id, proposal_id = payload["round_id"], payload["proposal_id"]
    none = ask("carry_round_on", round_id=round_id, proposal_id=99)
    assert none == {"refused": f"Round {round_id} has no review of proposal 99"}
    improver_api.fail_round(round_id, "boom")
    refused = {"refused": f"Round {round_id} is stopped"}
    assert ask("work_round", round_id=round_id) == refused
    carried_on = ask("carry_round_on", round_id=round_id, proposal_id=proposal_id)
    assert carried_on == refused
    unknown = ask("work_round", round_id=99)["refused"]
    assert unknown.startswith("Refused (404)")


def a_run(monkeypatch):
    return {"operation": "work_run", "run_id": new_dispatch([])["run_id"]}


def a_round(monkeypatch):
    return {"operation": "work_round", "round_id": new_round()}


def a_claim(monkeypatch):
    held("CLM-1004")
    sign_off("CLM-1004")
    on_model(monkeypatch, stub)
    return {"operation": "resume_claim", "claim_id": "CLM-1004"}


def a_stopped_claim(monkeypatch):
    api.start_claim("CLM-1004", "t")
    api.request("POST", "/claims/CLM-1004/stop")
    on_model(monkeypatch, stub)
    return {"operation": "carry_claim_on", "claim_id": "CLM-1004"}


@pytest.mark.parametrize(
    ("going", "working", "telling"),
    [
        (a_run, (dispatcher, "dispatch"), (api, "record_run_heartbeat")),
        (a_round, (improver, "work_round"), (improver_api, "record_heartbeat")),
        (
            reviewed_round,
            (improver, "carry_round_on"),
            (improver_api, "record_heartbeat"),
        ),
        (a_claim, (harness, "resume"), (api, "record_claim_heartbeat")),
        (
            a_stopped_claim,
            (harness, "resume_stopped"),
            (api, "record_claim_heartbeat"),
        ),
    ],
)
def test_the_app_is_told_that_work_is_going_until_it_ends(
    monkeypatch, going, working, telling
):
    """The first word fails, which the work outlives, and the app takes the next."""
    assert heartbeat.INTERVAL_SECONDS == 60
    monkeypatch.setattr(heartbeat, "INTERVAL_SECONDS", 0.01)
    tell, told, taken = getattr(*telling), [], threading.Event()
    ended = []

    def telling_the_app(work_id):
        told.append(work_id)
        if len(told) == 1:
            raise api.Refused("The app is busy")
        tell(work_id)
        taken.set()

    def works(*args):
        ended.append(taken.wait(5))
        return {"status": "done"}

    monkeypatch.setattr(*telling, telling_the_app)
    monkeypatch.setattr(*working, works)
    payload = going(monkeypatch)
    assert ask(**payload) == ACCEPTED
    work_ended()
    assert ended == [True]
    words = len(told)
    threading.Event().wait(0.05)
    assert len(told) == words
    assert set(told) == {next(v for k, v in payload.items() if k != "operation")}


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
