import itertools
from pathlib import Path
from typing import Any

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import ModelAPIError, ModelRateLimitError
from langchain_core.messages import AIMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import RunnableLambda

from agent import connections, harness
from agent.graph import claim_graph
from agent.tests.stubs import (
    StubModel,
    approval,
    call,
    claim,
    decision,
    declines,
    steps,
    stub,
    work,
)
from agent.tools import CLAIM_TOOLS

ROOT = Path(__file__).parent.parent.parent


def kinds(claim_id, kind):
    return [s["text"] for s in steps(claim_id) if s["kind"] == kind]


def refusals(claim_id):
    return [s for s in steps(claim_id) if s["kind"] == "refusal"]


def payments(claim_id):
    return [t for t in kinds(claim_id, "message") if t.startswith("Paid")]


def test_approve_under_limit_is_paid_once_by_the_graph():
    line = work("CLM-1001", stub(call("get_claim"), *approval(420)))
    assert line == "CLM-1001 approve $420.00 decided"
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["payment"]["amount"] == 420
    assert result["payment"]["signed_off_by"] is None
    assert len(payments("CLM-1001")) == 1


def test_approve_over_limit_waits_for_sign_off():
    line = work("CLM-1001", stub(*approval(1250)))
    assert line == "CLM-1001 approve $1,250.00 waiting for sign-off"
    result = claim("CLM-1001")
    assert result["status"] == "awaiting_signoff"
    assert result["payment"] is None
    graph = claim_graph(stub(), "")
    state = graph.get_state(harness.thread_config(result["thread_id"]))
    assert state.next == ("sign_off",)
    assert state.interrupts[0].value == {"claim_id": "CLM-1001", "payout": 1250}
    assert kinds("CLM-1001", "message")[-1] == "Waiting for a handler's sign-off."


@pytest.mark.parametrize("kind", ["decline", "refer"])
def test_decline_and_refer_end_without_paying(kind):
    work("CLM-1001", stub(decision(kind, 0)))
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["payment"] is None
    assert payments("CLM-1001") == []


def test_every_step_is_recorded():
    work(
        "CLM-1001",
        stub(
            AIMessage(
                content="Reading the claim.",
                tool_calls=[{"name": "get_claim", "args": {}, "id": "1"}],
            ),
            call("get_policy", {"policy_id": "POL-2001"}, "2"),
            decision("refer", 0, "3"),
        ),
    )
    recorded = steps("CLM-1001")
    assert [s["kind"] for s in recorded] == [
        "check",
        "message",
        "tool_call",
        "tool_result",
        "tool_call",
        "tool_result",
        "tool_call",
        "tool_result",
    ]
    assert recorded[0]["text"].startswith("No instructions.")
    assert recorded[2]["text"] == "get_claim {}"
    assert recorded[3]["text"].endswith("...")
    assert recorded[7]["text"].startswith('record_decision: {"status": "decided"')


def test_the_claim_agent_acts_only_on_its_own_claim():
    work("CLM-1001", stub(call("get_claim"), decision("decline", 0)))
    assert '"claim_id": "CLM-1001"' in kinds("CLM-1001", "tool_result")[0]
    assert claim("CLM-1002")["status"] == "waiting"


def test_the_claim_agent_cannot_pay():
    names = [t.name for t in CLAIM_TOOLS]
    assert "pay_claim" not in names
    assert "calculate_payout" in names


def test_sections_read_are_recorded_and_refusals_reach_the_model(context_layer):
    work(
        "CLM-1001",
        stub(
            call("search_documents", {"query": "third claim"}),
            call("read_section", {"document": "claims_manual", "number": 9}, "2"),
            call("read_section", {"document": "policy_wording", "number": 5}, "3"),
            call("read_section", {"document": "claims_manual", "number": 99}, "4"),
            decision("decline", 0, "5"),
        ),
    )
    assert kinds("CLM-1001", "lookup") == [
        'The documents on "third claim"',
        "Claims manual 9. Repeat claims",
        "Policy wording 5. Baggage and Personal Effects",
    ]
    refused = refusals("CLM-1001")[0]
    assert "read_section: No section 99 in claims_manual" in refused["text"]
    assert refused["detail"] == {"by": "the context layer"}
    assert claim("CLM-1001")["status"] == "decided"


def test_each_context_tool_is_a_lookup_with_its_file_and_source(context_layer):
    work(
        "CLM-1001",
        stub(
            call("lookup_term", {"term": "unattended"}),
            call("describe_fields", {"record": "previous_claim"}, "2"),
            call("get_plan", {"plan": "premium"}, "3"),
            call("get_claim_rules", {}, "4"),
            call("search_reference_data", {"query": "lisbon strike"}, "5"),
            call("search_documents", {"query": "wild animal"}, "6"),
            call("read_section", {"document": "policy_wording", "number": 3}, "7"),
            decision("decline", 0, "8"),
        ),
    )
    lookups = [s for s in steps("CLM-1001") if s["kind"] == "lookup"]
    assert [(s["detail"]["lookup"], s["text"]) for s in lookups] == [
        ("term", 'The term "unattended"'),
        ("fields", "The fields of an earlier claim"),
        ("plan", "The premium plan"),
        ("claim_rules", "The claim rules"),
        ("reference_search", 'Reference data on "lisbon strike"'),
        ("document_search", 'The documents on "wild animal"'),
        ("section", "Policy wording 3. Trip Delay"),
    ]
    files = [[f["file"] for f in s["detail"]["files"]] for s in lookups]
    assert files == [
        ["glossary.yaml"],
        ["data_dictionary.yaml"],
        ["plans.yaml"],
        ["claim_rules.yaml"],
        ["reference_data.yaml"],
        ["claims_manual.md"],
        ["policy_wording.md"],
    ]
    for lookup in lookups:
        for found in lookup["detail"]["files"]:
            assert set(found["source"]) == {"system", "owner", "reviewed"}
    assert '"sections": [5]' in lookups[0]["detail"]["answer"]
    assert kinds("CLM-1001", "tool_result")[-1].startswith("record_decision:")


def test_a_decision_section_14_refuses_goes_back_to_the_model():
    work("CLM-1001", stub(decision("approve", 420), *approval(420, "3")))
    refused = refusals("CLM-1001")[0]
    assert "record_decision: Refused (422): Claims manual section 14" in refused["text"]
    assert "the calculation for this attempt" in refused["text"]
    assert refused["detail"] == {"by": "the app"}
    recorded = claim("CLM-1001")["decision"]
    assert recorded["decided_by"] == "UnderCover Agent, version 1"
    assert recorded["calculation"][0]["step"] == "Hospital bill"
    assert sum(line["amount"] for line in recorded["calculation"]) == 420
    assert recorded["manual_version"] == "2026.2"
    assert claim("CLM-1001")["payment"]["amount"] == 420


def test_only_seeding_reads_the_evals():
    for folder in ["agent", "backend"]:
        for path in (ROOT / folder).rglob("*"):
            reader = path == ROOT / "backend" / "seed.py"
            if path.suffix in {".py", ".md"} and "tests" not in path.parts:
                assert reader or "evals/" not in path.read_text(), path


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("MODEL_REQUESTS_PER_MINUTE", raising=False)
    default = connections.chat_model("openai/gpt-6-luna", "low")
    assert default.model_name == "openai/gpt-6-luna"
    assert default.reasoning_effort == "low"
    assert default.rate_limiter is None
    assert connections.model_settings("openai/gpt-6-luna", "low") == {
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "low",
    }
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    free = connections.chat_model("openai/gpt-6-luna", "low")
    assert free.model_name == "openrouter/free"
    assert free.reasoning_effort is None
    assert connections.model_settings("openai/gpt-6-luna", "low") == {
        "model": "openrouter/free",
        "reasoning_effort": "default",
    }


def test_rate_limiter_is_shared(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("MODEL_REQUESTS_PER_MINUTE", "18")
    first = connections.chat_model("openai/gpt-6-luna", "low")
    second = connections.chat_model("deepseek/deepseek-v4.1-flash", "high")
    assert first.rate_limiter is second.rate_limiter
    assert isinstance(first.rate_limiter, InMemoryRateLimiter)
    assert first.rate_limiter.requests_per_second == pytest.approx(0.3)


def test_the_harness_reaches_outside_services_only_through_connections():
    for module in ("harness.py", "graph.py"):
        text = (ROOT / "agent" / module).read_text()
        for name in (
            "ChatOpenAI",
            "ConnectionPool",
            "CallbackHandler",
            "PostgresSaver",
        ):
            assert name not in text


def test_work_claim_reports_the_decision():
    assert work("CLM-1001", declines()) == "CLM-1001 decline $0.00 decided"


def failing(message):
    """A model that fails on every call, through all of its retries."""
    return StubModel(replies=(RuntimeError(message) for _ in itertools.count()))


def test_a_failure_puts_the_claim_back():
    line = work("CLM-1001", failing("the model broke"))
    assert line == (
        "CLM-1001 failed (RuntimeError: the model broke), back in the queue (attempt 1)"
    )
    result = claim("CLM-1001")
    assert result["status"] == "waiting"
    assert result["attempts"] == 1
    assert kinds("CLM-1001", "error") == ["RuntimeError: the model broke"]


def test_a_second_failure_leaves_the_claim_for_a_handler():
    work("CLM-1001", failing("once"))
    line = work("CLM-1001", failing("twice"))
    assert line.endswith("left for a handler after 2 attempts")
    assert claim("CLM-1001")["status"] == "needs_handler"


def test_finishing_without_a_decision_is_a_failure():
    line = work("CLM-1001", stub(AIMessage(content="I am not sure.")))
    assert "without recording a decision" in line
    assert claim("CLM-1001")["status"] == "waiting"


def test_an_agent_that_loops_is_stopped_after_30_model_calls():
    calls = itertools.count(1)
    looping = StubModel(
        replies=(call("get_claim", n=str(next(calls))) for _ in itertools.count())
    )
    line = work("CLM-1001", looping)
    assert "ModelCallLimitExceeded: over 30 model calls" in line
    assert next(calls) == 31
    assert claim("CLM-1001")["status"] == "waiting"


def test_a_provider_error_is_retried():
    work(
        "CLM-1001",
        stub(
            ModelAPIError("502 Bad Gateway"),
            decision("decline", 0),
            AIMessage(content="Declined."),
        ),
    )
    assert claim("CLM-1001")["status"] == "decided"
    assert kinds("CLM-1001", "error") == []


def test_a_rate_limit_is_retried():
    work(
        "CLM-1001",
        stub(
            ModelRateLimitError("429 Too Many Requests"),
            decision("decline", 0),
            AIMessage(content="Declined."),
        ),
    )
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["attempts"] == 0
    assert kinds("CLM-1001", "error") == []


def test_a_lasting_rate_limit_leaves_the_claim_in_progress():
    limited = StubModel(
        replies=(ModelRateLimitError("429 Too Many Requests") for _ in range(10))
    )
    with pytest.raises(ModelRateLimitError):
        work("CLM-1001", limited)
    result = claim("CLM-1001")
    assert result["status"] == "in_progress"
    assert result["attempts"] == 0
    assert kinds("CLM-1001", "error") == []


def test_a_claim_that_is_not_waiting_is_not_worked():
    work("CLM-1001", declines())
    line = work("CLM-1001", declines())
    assert line == "CLM-1001 is decided, so there is nothing to work on"
    assert len(kinds("CLM-1001", "tool_call")) == 1


def test_a_failure_before_the_claim_starts(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    line = work("CLM-1001")
    assert (
        line == "CLM-1001 failed before it started (KeyError: 'OPENROUTER_API_KEY'), "
        "still waiting"
    )


def test_payout_tool_returns_the_backends_calculation():
    lines = [
        {
            "description": "Hotel",
            "amount": 120,
            "quantity": 1,
            "kind": "expense",
            "nights": 0,
            "hours": 0,
        }
    ]
    work(
        "CLM-1001",
        stub(
            call(
                "calculate_payout",
                {"benefit": "trip_delay", "lines": lines, "paid_by_others": 0},
            ),
            decision("approve", 120),
        ),
    )
    result = [t for t in kinds("CLM-1001", "tool_result") if "calculate_payout" in t]
    assert '"payout": 120.0' in result[0]
    assert '"needs_sign_off": false' in result[0]


def test_no_tracing_without_langfuse_keys(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    assert connections.traced("CLM-1001-abc", ["run-7"]) == {}


def test_tracing_in_one_session_per_thread(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://127.0.0.1:9")
    config: Any = connections.traced("CLM-1001-abc", [])
    assert config["metadata"] == {"langfuse_session_id": "CLM-1001-abc"}
    assert isinstance(config["callbacks"][0], connections.CallbackHandler)


def test_a_claim_in_a_run_is_tagged_with_it(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://127.0.0.1:9")
    config: Any = harness.thread_config("CLM-1001-abc", ("run-7",))
    assert config["metadata"] == {
        "langfuse_session_id": "CLM-1001-abc",
        "langfuse_tags": ["run-7"],
    }
    assert config["configurable"] == {"thread_id": "CLM-1001-abc"}


def test_new_thread_is_named_after_the_claim():
    first, second = harness.new_thread("CLM-1001"), harness.new_thread("CLM-1001")
    assert first.startswith("CLM-1001-")
    assert first != second


def test_a_claim_is_a_trace_of_its_own_inside_another_graphs_node():
    class Recorder(BaseCallbackHandler):
        names: list[str] = []

        def on_chain_start(self, serialized, inputs, **kwargs):
            self.names.append(kwargs.get("name") or "")

    def in_a_tool(_):
        return work("CLM-1001", declines())

    recorder = Recorder()
    RunnableLambda(in_a_tool, name="work_claim_tool").invoke(
        None, {"callbacks": [recorder]}
    )
    assert recorder.names == ["work_claim_tool"]
    assert claim("CLM-1001")["status"] == "decided"


def test_an_approval_at_0_goes_back_to_the_model_and_ends_decided():
    work(
        "CLM-1024",
        stub(decision("approve", 0), decision("refer", 0, "3")),
    )
    assert "decline or refer" in kinds("CLM-1024", "refusal")[0]
    result = claim("CLM-1024")
    assert result["status"] == "decided"
    assert result["decision"]["decision"] == "refer"
