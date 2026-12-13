"""The dispatcher: a run's claims worked N at once, with problems put right."""

import itertools
import threading
import time

import pytest
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver

from agent import __main__ as cli
from agent import api, connections, dispatcher, harness
from agent.graph import claim_graph
from agent.tests.stubs import (
    StubModel,
    approval,
    assignment,
    call,
    claim,
    decision,
    declines,
    new_dispatch,
    steps,
    stub,
)

real_work = harness.work


@pytest.fixture(autouse=True)
def no_dispatch_waits(monkeypatch):
    monkeypatch.setattr(dispatcher, "RETRY_DELAY", 0.0)


def scripted(monkeypatch, models):
    """Give each claim the next of its scripted models, and the rest declines."""
    scripts = {claim_id: iter(found) for claim_id, found in models.items()}

    def work(claim_id, assignment):
        script = scripts.get(claim_id)
        llm = next(script) if script else declines()
        return real_work(claim_id, assignment, llm)

    monkeypatch.setattr(harness, "work", work)


def rate_limits():
    return StubModel(replies=iter([ModelRateLimitError("429")] * 10))


def tool_calls(claim_id):
    return [s["text"].split()[0] for s in steps(claim_id) if s["kind"] == "tool_call"]


def test_a_run_with_no_claims_finishes():
    assert dispatcher.dispatch(new_dispatch([]))["status"] == "finished"


@pytest.mark.parametrize("concurrency", [3, 8])
def test_never_more_than_n_claims_at_once(monkeypatch, concurrency):
    lock = threading.Lock()
    working, most, worked = [0], [0], []

    def stand_in(claim_id, assignment):
        with lock:
            working[0] += 1
            most[0] = max(most[0], working[0])
        time.sleep(0.05)
        api.start_claim(claim_id, "t")
        api.record_decision(
            claim_id,
            {
                "decision": "decline",
                "payout": 0,
                "section": "-",
                "reason": "-",
                "decided_by": "A test",
            },
        )
        with lock:
            working[0] -= 1
            worked.append(claim_id)
        return f"{claim_id} declined"

    monkeypatch.setattr(harness, "work", stand_in)
    eight = [c["claim_id"] for c in api.claims()[:8]]
    finished = dispatcher.dispatch(new_dispatch(eight, concurrency))
    assert sorted(worked) == sorted(eight)
    assert most[0] == concurrency
    assert finished["status"] == "finished"


def test_a_limited_dispatch_works_its_claims_n_at_once_and_ends(monkeypatch):
    going = threading.Semaphore(3)

    def works(claim_id, assignment):
        assert going.acquire(blocking=False)
        time.sleep(0.05)
        line = real_work(claim_id, assignment, declines())
        going.release()
        return line

    monkeypatch.setattr(harness, "work", works)
    run = new_dispatch(concurrency=3, max_claims=5)
    finished = dispatcher.dispatch(run)
    worked = {c["claim_id"] for c in api.claims() if c["status"] == "decided"}
    assert worked == {c["claim_id"] for c in run["claims"]}
    assert len(worked) == 5
    assert finished["status"] == "finished"
    assert {c["status"] for c in api.claims()} == {"decided", "waiting"}


def test_a_claim_that_fails_takes_no_other_claims_place(monkeypatch):
    run = new_dispatch(max_claims=2)
    first, second = [c["claim_id"] for c in run["claims"]]
    scripted(monkeypatch, {first: [failing(), declines()]})
    dispatcher.dispatch(run)
    assert claim(first)["attempts"] == 1
    worked = {c["claim_id"] for c in api.claims() if c["status"] != "waiting"}
    assert worked == {first, second}


@pytest.mark.parametrize(
    "error", [ModelRateLimitError("429"), ModelTimeoutError("timed out")]
)
def test_a_rate_limit_carries_on_as_the_same_attempt(monkeypatch, error):
    first = StubModel(
        replies=iter(
            [
                call("get_claim"),
                call("get_policy", {"policy_id": "POL-2001"}, "2"),
                *[error] * 10,
            ]
        )
    )
    scripted(monkeypatch, {"CLM-1001": [first, stub(decision("decline", 0, "3"))]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["attempts"] == 0
    assert tool_calls("CLM-1001") == ["get_claim", "get_policy", "record_decision"]


def test_lasting_rate_limits_leave_the_claim_in_progress(monkeypatch):
    scripted(
        monkeypatch,
        {
            "CLM-1001": [
                stub(call("get_claim"), *[ModelRateLimitError("429")] * 10),
                *[rate_limits() for _ in range(dispatcher.RETRIES)],
                stub(decision("decline", 0, "2")),
            ]
        },
    )
    finished = dispatcher.dispatch(new_dispatch(["CLM-1001", "CLM-1002"]))
    stopped = claim("CLM-1001")
    assert stopped["status"] == "in_progress"
    assert claim("CLM-1002")["status"] == "decided"
    assert finished["status"] == "finished"
    assert finished["summary"]["in_progress"][0] == "CLM-1001"

    assert new_dispatch()["claims"][0]["claim_id"] == "CLM-1001"
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["thread_id"] == stopped["thread_id"]
    assert result["attempts"] == 0
    assert tool_calls("CLM-1001") == ["get_claim", "record_decision"]


def failing():
    return StubModel(replies=(RuntimeError("boom") for _ in itertools.count()))


def test_a_claim_that_fails_is_tried_once_more_in_the_same_dispatch(monkeypatch):
    scripted(monkeypatch, {"CLM-1001": [failing(), declines()]})
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["attempts"] == 1
    errors = [s for s in steps("CLM-1001") if s["kind"] == "error"]
    assert errors[0]["text"] == "RuntimeError: boom"


def test_a_claim_that_fails_twice_is_left_for_a_handler(monkeypatch):
    scripted(monkeypatch, {"CLM-1001": [failing(), failing()]})
    finished = dispatcher.dispatch(new_dispatch(["CLM-1001", "CLM-1002"]))
    assert claim("CLM-1001")["status"] == "needs_handler"
    assert claim("CLM-1002")["status"] == "decided"
    assert finished["status"] == "finished"
    assert finished["summary"]["needs_handler"] == ["CLM-1001"]


def test_nothing_is_decided_or_paid_twice_across_a_retry(monkeypatch):
    pay = api.pay
    timeouts = iter([ModelTimeoutError("timed out")])

    def times_out_once(claim_id, amount):
        error = next(timeouts, None)
        if error:
            raise error
        return pay(claim_id, amount)

    monkeypatch.setattr(api, "pay", times_out_once)
    scripted(monkeypatch, {"CLM-1001": [stub(*approval(420)), stub()]})
    finished = dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["payment"]["amount"] == 420
    assert tool_calls("CLM-1001") == ["calculate_payout", "record_decision"]
    paid = [s for s in steps("CLM-1001") if s["text"] == "Paid the approved payout."]
    assert len(paid) == 1
    assert finished["summary"]["approved"] == 1


def test_a_dispatch_leaves_a_claim_waiting_for_sign_off(monkeypatch):
    scripted(monkeypatch, {"CLM-1003": [stub(*approval(1250))]})
    finished = dispatcher.dispatch(new_dispatch(["CLM-1003"]))
    held = claim("CLM-1003")
    assert held["status"] == "awaiting_signoff"
    graph = claim_graph(stub(), "")
    assert graph.get_state(harness.thread_config(held["thread_id"])).interrupts
    assert finished["summary"]["awaiting_signoff"] == [
        {"claim_id": "CLM-1003", "payout": 1250}
    ]


def test_each_claim_run_gets_its_own_saver_on_one_pool(monkeypatch):
    built = connections.build_pool("postgresql://user:pass@127.0.0.1:9/db")
    monkeypatch.setattr(connections, "pool", lambda: built)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@127.0.0.1:9/db")
    first, second = connections.checkpointer(), connections.checkpointer()
    assert isinstance(first, PostgresSaver)
    assert isinstance(second, PostgresSaver)
    assert first is not second
    assert first.conn is built
    assert second.conn is built
    assert built.max_size == 4


def test_without_a_database_every_run_shares_one_saver():
    first, second = connections.checkpointer(), connections.checkpointer()
    assert isinstance(first, InMemorySaver)
    assert first is second


def test_the_command_line_carries_on_then_works_one_claim(monkeypatch, capsys):
    with pytest.raises(KeyboardInterrupt):
        real_work(
            "CLM-1002", assignment(), stub(call("get_claim"), KeyboardInterrupt())
        )
    scripted(monkeypatch, {})
    cli.cli(["CLM-1001"])
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1002 decline $0.00 decided",
        "CLM-1001 decline $0.00 decided",
    ]


def test_the_command_line_tries_a_failed_claim_once_more(monkeypatch, capsys):
    scripted(monkeypatch, {"CLM-1001": [failing(), declines()]})
    cli.cli(["CLM-1001"])
    out = capsys.readouterr().out
    assert "back in the queue (attempt 1)" in out
    assert out.splitlines()[-1] == "CLM-1001 decline $0.00 decided"


def test_the_command_line_reports_a_lasting_rate_limit(monkeypatch, capsys):
    scripted(monkeypatch, {"CLM-1001": [rate_limits()]})
    cli.cli(["CLM-1001"])
    assert "stays in progress" in capsys.readouterr().out
    assert claim("CLM-1001")["status"] == "in_progress"


def test_the_command_line_needs_a_claim_id():
    with pytest.raises(SystemExit):
        cli.cli([])


def test_finishing_without_a_decision_is_a_failure(monkeypatch):
    scripted(
        monkeypatch,
        {"CLM-1001": [stub(AIMessage(content="Unsure.")), stub(AIMessage("Still."))]},
    )
    dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    assert claim("CLM-1001")["status"] == "needs_handler"
