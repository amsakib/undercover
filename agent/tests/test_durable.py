"""The claim agent's durable state: waiting for a sign-off, and carrying on
after a restart. A restart is a new graph on the same checkpointer."""

import itertools

import pytest

from agent import api, connections, harness
from agent.graph import claim_graph
from agent.tests.stubs import (
    StubModel,
    assignment,
    call,
    claim,
    decision,
    declines,
    steps,
    stub,
    work,
)


def tool_calls(claim_id):
    return [s["text"].split()[0] for s in steps(claim_id) if s["kind"] == "tool_call"]


def stopped_after_two_steps(claim_id):
    """Work a claim and stop it, like Ctrl-C, after its first two tool calls."""
    with pytest.raises(KeyboardInterrupt):
        work(
            claim_id,
            stub(
                call("get_claim"),
                call("get_policy", {"policy_id": "POL-2001"}, "2"),
                KeyboardInterrupt(),
            ),
        )


def test_after_a_paying_sign_off_the_thread_finishes_without_paying(monkeypatch):
    work("CLM-1001", stub(decision("approve", 1250)))
    api.request(
        "POST",
        "/claims/CLM-1001/sign-off",
    )
    signed = claim("CLM-1001")
    assert signed["status"] == "decided"
    assert signed["payment"]["paid_by"] == "Dana Whitfield"

    def no_payment(*args):
        raise AssertionError("the agent paid after a sign-off")

    monkeypatch.setattr(api, "pay", no_payment)
    graph = claim_graph(stub(), "")
    config = harness.thread_config(signed["thread_id"])
    assert graph.get_state(config).interrupts
    line = work("CLM-1001", stub())
    assert line == "CLM-1001 approve $1,250.00 decided"
    assert not graph.get_state(config).next
    assert claim("CLM-1001")["payment"] == signed["payment"]

    again = work("CLM-1001", stub())
    assert again == "CLM-1001 approve $1,250.00 decided"
    texts = [s["text"] for s in steps("CLM-1001")]
    assert texts.count("Signed off and paid by the handler.") == 1
    assert "Paid the approved payout." not in texts


def test_a_claim_waiting_for_sign_off_is_left_alone():
    work("CLM-1001", stub(decision("approve", 1250)))
    line = work("CLM-1001", stub())
    assert line == "CLM-1001 is awaiting_signoff, so there is nothing to work on"
    assert claim("CLM-1001")["payment"] is None


def test_a_stopped_claim_carries_on_from_its_last_step():
    stopped_after_two_steps("CLM-1001")
    stopped = claim("CLM-1001")
    assert stopped["status"] == "in_progress"
    assert stopped["attempts"] == 0

    line = work("CLM-1001", stub(decision("approve", 420, "3")))
    assert line == "CLM-1001 approve $420.00 decided"
    result = claim("CLM-1001")
    assert result["thread_id"] == stopped["thread_id"]
    assert result["attempts"] == 0
    assert result["payment"]["amount"] == 420
    assert tool_calls("CLM-1001") == ["get_claim", "get_policy", "record_decision"]


def test_a_stop_after_the_decision_is_recorded_leaves_one_decision(monkeypatch):
    record = api.record_decision

    def record_then_stop(claim_id, body):
        record(claim_id, body)
        raise KeyboardInterrupt

    monkeypatch.setattr(api, "record_decision", record_then_stop)
    with pytest.raises(KeyboardInterrupt):
        work("CLM-1001", stub(decision("approve", 420)))
    decided_at = claim("CLM-1001")["decision"]["decided_at"]
    monkeypatch.setattr(api, "record_decision", record)

    work("CLM-1001", stub())
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["decision"]["decided_at"] == decided_at
    assert result["payment"]["amount"] == 420


def test_a_claim_that_fails_with_an_error_starts_afresh():
    failing = StubModel(replies=(RuntimeError("boom") for _ in itertools.count()))
    work("CLM-1001", failing)
    first = claim("CLM-1001")
    assert first["status"] == "waiting"
    assert first["attempts"] == 1
    config = harness.thread_config(first["thread_id"])
    assert connections.checkpointer().get_tuple(config) is None

    work("CLM-1001", declines())
    second = claim("CLM-1001")
    assert second["thread_id"] != first["thread_id"]
    assert second["status"] == "decided"
    assert second["attempts"] == 1


def test_a_claim_with_no_saved_step_starts_its_thread():
    api.start_claim("CLM-1005", "CLM-1005-t")
    line = work("CLM-1005", declines())
    assert line == "CLM-1005 decline $0.00 decided"
    assert claim("CLM-1005")["attempts"] == 0


def test_an_evaluation_clears_a_held_claims_saved_progress():
    harness.work("CLM-1001", assignment(7, False), stub(decision("approve", 1250)))
    held = claim("CLM-1001")
    assert held["status"] == "awaiting_signoff"
    config = harness.thread_config(held["thread_id"])
    assert connections.checkpointer().get_tuple(config) is None


def test_signed_off_claims_are_the_ones_the_service_picks_up():
    work("CLM-1001", stub(decision("approve", 1250)))
    stopped_after_two_steps("CLM-1002")
    api.request(
        "POST",
        "/claims/CLM-1001/sign-off",
    )
    assert [c["claim_id"] for c in harness.in_progress()] == ["CLM-1002"]
    assert [c["claim_id"] for c in harness.signed_off()] == ["CLM-1001"]
