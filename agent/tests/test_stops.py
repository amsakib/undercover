"""Stopping the agent from the app and resuming it: no model call starts after the
stop, nothing is left half done, and the work carries on from where it got to."""

import threading

import pytest
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage

from agent import api, check, dispatcher, graph, harness
from agent.tests.serving import ask, reach_the_agent, work_ended
from agent.tests.stubs import (
    approval,
    call,
    check_with,
    claim,
    decision,
    declines,
    new_dispatch,
    on_model,
    screening,
    send_back,
    steps,
    stub,
    work,
)
from agent.tests.test_dispatcher import scripted, tool_calls

NOTE = "The hotel receipt covers two nights, but the delay was one."


@pytest.fixture(autouse=True)
def no_dispatch_waits(monkeypatch):
    monkeypatch.setattr(dispatcher, "RETRY_DELAY", 0.0)


def stop(claim_id):
    return api.request("POST", f"/claims/{claim_id}/stop")


def meanwhile(act, reply):
    """A model's reply, with something else happening during its call."""

    def during(messages):
        act()
        return reply

    return during


def never(messages):
    raise AssertionError("a model call started after the stop")


def assert_stopped_without_failing(claim_id="CLM-1001"):
    """A claim that failed while a stop waited is stopped too, but counts the try."""
    found = claim(claim_id)
    assert (found["status"], found["attempts"]) == ("stopped", 0)


def stopped_after_a_lookup(monkeypatch, claim_id="CLM-1001"):
    """Work a claim in a dispatch, and stop it during its second model call."""
    model = stub(
        call("get_claim"),
        meanwhile(
            lambda: stop(claim_id), call("get_policy", {"policy_id": "POL-2001"}, "2")
        ),
        never,
    )
    scripted(monkeypatch, {claim_id: [model]})
    return dispatcher.dispatch(new_dispatch([claim_id]))


def resume_stopped(claim_id, llm):
    """Resume a stopped claim as the agent does, on a scripted model."""
    return harness.resume_stopped(harness.stopped_work(claim_id, llm))


def test_a_stop_during_a_model_call_lets_its_tools_finish(monkeypatch):
    run = stopped_after_a_lookup(monkeypatch)
    assert_stopped_without_failing()
    assert tool_calls("CLM-1001") == ["get_claim", "get_policy"]
    kinds = [s["kind"] for s in steps("CLM-1001")]
    assert kinds.count("tool_result") == 2
    assert kinds[-1] == "stopped"
    assert (run["status"], run["summary"]["stopped"]) == ("finished", ["CLM-1001"])


def test_a_stop_between_rate_limit_retries_makes_no_more_calls(monkeypatch):
    limited = meanwhile(lambda: stop("CLM-1001"), ModelRateLimitError("429"))
    scripted(monkeypatch, {"CLM-1001": [stub(call("get_claim"), limited, never)]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    assert_stopped_without_failing()


def test_a_stop_between_the_dispatchers_retries_makes_no_more_calls(monkeypatch):
    limit = ModelRateLimitError("429")
    last = meanwhile(lambda: stop("CLM-1001"), limit)
    first = stub(*[limit] * graph.RATE_LIMIT_RETRIES, last)
    scripted(monkeypatch, {"CLM-1001": [first, stub(never)]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    assert_stopped_without_failing()


def test_a_stop_during_the_check_starts_no_second_attempt(monkeypatch):
    unreadable = meanwhile(lambda: stop("CLM-1001"), AIMessage("Looks fine to me."))
    check_with(monkeypatch, stub(unreadable, never))
    scripted(monkeypatch, {"CLM-1001": [stub(never)]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    assert_stopped_without_failing()
    check_with(monkeypatch, stub(screening()))
    assert resume_stopped("CLM-1001", declines()).endswith("$0.00 decided")


def test_a_stop_while_a_decision_is_recorded_still_pays_it_once(monkeypatch):
    record, pay, paid = api.record_decision, api.pay, []

    def stopped_meanwhile(claim_id, body):
        stop(claim_id)
        return record(claim_id, body)

    def counted(claim_id, amount):
        paid.append(amount)
        return pay(claim_id, amount)

    monkeypatch.setattr(api, "record_decision", stopped_meanwhile)
    monkeypatch.setattr(api, "pay", counted)
    scripted(monkeypatch, {"CLM-1001": [stub(*approval(420), never)]})
    run = dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    decided = claim("CLM-1001")
    assert (decided["status"], decided["stopping"]) == ("decided", False)
    assert paid == [420]
    assert run["summary"]["paid"] == [{"claim_id": "CLM-1001", "payout": 420}]
    assert run["unfinished"] == []


def test_a_stopped_claim_carries_on_where_it_stopped(monkeypatch):
    stopped_after_a_lookup(monkeypatch)
    stopped = claim("CLM-1001")
    line = resume_stopped("CLM-1001", stub(*approval(420, "3")))
    assert line == "CLM-1001 approve $420.00 decided"
    decided = claim("CLM-1001")
    assert decided["thread_id"] == stopped["thread_id"]
    assert decided["attempts"] == 0
    assert decided["payment"]["amount"] == 420
    assert tool_calls("CLM-1001") == [
        "get_claim",
        "get_policy",
        "calculate_payout",
        "record_decision",
    ]
    with pytest.raises(harness.CannotResume, match="CLM-1001 is decided, not stopped"):
        resume_stopped("CLM-1001", stub())


def test_a_claim_stopped_before_its_first_call_starts_when_resumed(monkeypatch):
    start_claim = api.start_claim

    def stopped_meanwhile(claim_id, thread_id):
        start_claim(claim_id, thread_id)
        stop(claim_id)

    monkeypatch.setattr(api, "start_claim", stopped_meanwhile)
    monkeypatch.setattr(check, "checker", lambda: stub(never))
    scripted(monkeypatch, {"CLM-1001": [stub(never)]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    assert_stopped_without_failing()
    check_with(monkeypatch, stub(screening()))
    assert resume_stopped("CLM-1001", declines()).endswith("$0.00 decided")
    assert tool_calls("CLM-1001") == ["record_decision"]


def test_a_claim_that_failed_while_stopping_starts_afresh(monkeypatch):
    broken = meanwhile(lambda: stop("CLM-1001"), api.Refused("It broke."))
    scripted(monkeypatch, {"CLM-1001": [stub(call("get_claim"), broken), stub(never)]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    failed = claim("CLM-1001")
    assert (failed["status"], failed["attempts"]) == ("stopped", 1)
    assert resume_stopped("CLM-1001", declines()).endswith("$0.00 decided")
    assert claim("CLM-1001")["attempts"] == 1


def test_a_claim_stopped_before_it_read_a_note_gets_it_when_resumed(monkeypatch):
    work("CLM-1001", stub(*approval(1250)))
    send_back("CLM-1001", NOTE)
    paused = harness.paused_work("CLM-1001", stub(never))
    assert stop("CLM-1001")["stopping"] is True
    assert harness.resume(paused) == (
        "CLM-1001 stopped by a handler, until it's resumed"
    )
    assert claim("CLM-1001")["status"] == "stopped"
    seen = []

    def reads(messages):
        seen.extend(messages)
        return decision("decline", 0, "9")

    assert resume_stopped("CLM-1001", stub(reads)).endswith("$0.00 decided")
    assert len([m for m in seen if NOTE in m.text]) == 1


def test_a_dispatch_stopped_partway_is_resumed_and_finished(monkeypatch):
    """Two at once: the first claim is decided, the stop comes while the next two are
    at their models, and the last two never start."""
    run = new_dispatch(concurrency=2, max_claims=5)
    run_id = run["run_id"]
    first, second, third, *last = [c["claim_id"] for c in run["claims"]]
    third_going, stopping = threading.Event(), threading.Event()

    def stop_dispatch():
        assert third_going.wait(5)
        api.request("POST", f"/dispatches/{run_id}/stop")
        stopping.set()

    def wait_for_the_stop():
        third_going.set()
        assert stopping.wait(5)

    models = {
        second: [stub(meanwhile(stop_dispatch, call("get_claim")), never)],
        third: [stub(meanwhile(wait_for_the_stop, call("get_claim")), never)],
    }
    with monkeypatch.context() as patch:
        scripted(patch, models)
        ended = dispatcher.dispatch(run)
    assert ended["status"] == "stopped"
    assert ended["stop_reason"] == "Stopped by Dana Whitfield"
    assert claim(first)["status"] == "decided"
    assert ended["summary"]["stopped"] == [second, third]
    assert ended["summary"]["not_started"] == last

    on_model(monkeypatch, declines)
    reach_the_agent(monkeypatch)
    resumed = api.request("POST", f"/dispatches/{run_id}/resume")["run_id"]
    work_ended()
    again = api.run(resumed)
    assert [c["claim_id"] for c in again["claims"]] == [second, third, *last]
    assert (again["status"], again["unfinished"]) == ("finished", [])
    for claim_id in (first, second, third, *last):
        assert claim(claim_id)["status"] == "decided"
        assert tool_calls(claim_id).count("record_decision") == 1


def test_the_agent_carries_a_stopped_claim_on_once(monkeypatch):
    stopped_after_a_lookup(monkeypatch)
    on_model(monkeypatch, declines)
    reach_the_agent(monkeypatch)
    assert api.request("POST", "/claims/CLM-1001/resume")["claim_id"] == "CLM-1001"
    work_ended()
    assert claim("CLM-1001")["status"] == "decided"
    assert ask("carry_claim_on", claim_id="CLM-1001") == {
        "refused": "CLM-1001 is decided, not stopped"
    }


def test_a_stopped_claim_that_something_else_took_is_refused(monkeypatch):
    stopped_after_a_lookup(monkeypatch)
    on_model(monkeypatch, declines)

    def beaten(claim_id, taken_by):
        raise api.Refused("Refused (409): Claim CLM-1001 is in_progress")

    monkeypatch.setattr(api, "take_claim", beaten)
    refused = ask("carry_claim_on", claim_id="CLM-1001")["refused"]
    assert "is in_progress" in refused
    assert claim("CLM-1001")["status"] == "stopped"
