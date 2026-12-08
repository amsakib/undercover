"""The harness: runs the claim agent, saves its progress, and recovers when it stops.

The claim agent is a LangGraph graph that first has the claim checked for hidden
instructions, then decides it and pays an approval up to the limit. A payout
over the limit waits for a handler's sign-off, which pays it; the thread then
finishes without paying. Its progress is
saved after every step, so a claim that is stopped partway, or signed off while
the agent was away, carries on from where it got to. `work` is the one way in:
the dispatcher, the command line and the agent's service all call it.
"""

import contextvars
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from langchain_core.exceptions import ModelError, ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.types import Command, RetryPolicy, interrupt

from agent import api, check, connections
from agent.tools import CLAIM_TOOLS, ClaimContext

MAX_MODEL_CALLS = 30
RETRIES = 2
RETRY_DELAY = 2.0
RATE_LIMIT_RETRIES = 4
RATE_LIMIT_DELAY = 10.0
MAX_DELAY = 60.0
STEP_TEXT_LIMIT = 1000
REASON_LIMIT = 200
PASSED_ON = (ModelRateLimitError, ModelTimeoutError)

ClaimGraph = CompiledStateGraph[Any, ClaimContext, Any, Any]


class ModelCallLimitExceeded(Exception):
    """A claim agent made more model calls than any claim should need."""


class ClaimState(TypedDict):
    """What the claim agent's graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    model_calls: int
    status: str
    decision: dict[str, Any]
    check: str


@dataclass(frozen=True)
class Assignment:
    """What a claim agent works to: its run and round, if any, whether a claim
    that stops for a sign-off keeps waiting, and the configuration's version."""

    run_id: int | None
    round_id: int | None
    keep_waiting: bool
    version: dict[str, str]

    def tags(self) -> list[str]:
        """The run and round to tag the claim's trace with."""
        found = [] if self.run_id is None else [f"run-{self.run_id}"]
        return found + ([] if self.round_id is None else [f"round-{self.round_id}"])


def current_assignment() -> Assignment:
    """Work a claim outside any run, on the current version, keeping it waiting
    for a sign-off."""
    return Assignment(None, None, True, api.current_version())


def model_settings(version: dict[str, str]) -> dict[str, str]:
    """The model and reasoning effort a version actually runs with, as a run
    records them."""
    return connections.model_settings(version["model"], version["reasoning_effort"])


def new_thread(claim_id: str) -> str:
    """Name a new thread for a claim, such as CLM-1001-3f2a9c1b."""
    return f"{claim_id}-{uuid4().hex[:8]}"


def thread_config(thread_id: str, tags: tuple[str, ...] = ()) -> RunnableConfig:
    """The config for one run of a claim's thread, traced in its session and
    tagged with its run and round."""
    return {
        **connections.traced(thread_id, list(tags)),
        "configurable": {"thread_id": thread_id},
    }


def clock() -> datetime:
    """The time now, in UTC."""
    return datetime.now(UTC)


def record_model_call(context: ClaimContext, reply: AIMessage) -> None:
    """Record one model call's tokens and its cost, with its run."""
    api.record_model_call(
        context.claim_id, {"run_id": context.run_id, **connections.usage(reply)}
    )


def rate_limited(error: Exception) -> bool:
    """Whether the model provider refused a request for its rate limit."""
    return isinstance(error, ModelRateLimitError)


def retryable(error: Exception) -> bool:
    """Whether another error from the model provider is worth retrying."""
    if isinstance(error, ModelError):
        return error.is_retryable and not rate_limited(error)
    return not isinstance(
        error, (api.Refused, ModelCallLimitExceeded, check.Unreadable)
    )


def retry_policies() -> list[RetryPolicy]:
    """Retry the model, rate limits with a longer backoff."""
    return [
        RetryPolicy(
            initial_interval=RATE_LIMIT_DELAY,
            max_interval=MAX_DELAY,
            max_attempts=RATE_LIMIT_RETRIES + 1,
            jitter=False,
            retry_on=rate_limited,
        ),
        RetryPolicy(
            initial_interval=RETRY_DELAY,
            max_interval=MAX_DELAY,
            max_attempts=RETRIES + 1,
            jitter=False,
            retry_on=retryable,
        ),
    ]


def show_refusal(refusal: api.Refused) -> str:
    """Show the agent why the backend refused a tool call, so it can carry on."""
    return str(refusal)


def check_claim(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
    """Screen the claim before the claim agent's model sees it, recording each
    attempt's cost; a flagged claim is referred with the check's reason."""
    context = runtime.context
    screening = check.screen(
        api.claim(context.claim_id), lambda reply: record_model_call(context, reply)
    )
    found = {"check": check.summary(screening)}
    if not screening.instructions_found:
        return found
    claim = api.record_decision(context.claim_id, check.referral(screening))
    return found | {"status": claim["status"], "decision": claim["decision"]}


def after_check(state: ClaimState) -> str:
    """Go on to the claim agent, unless the check referred the claim."""
    return END if state["status"] == "decided" else "agent"


def after_agent(state: ClaimState) -> str:
    """Run the tools the model asked for, or stop when it asks for none."""
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"
    return END


def after_tools(state: ClaimState) -> str:
    """Pay an approval, after a sign-off when the backend asks for one."""
    status = state["status"]
    if status == "awaiting_signoff":
        return "sign_off"
    if status == "in_progress" and state["decision"]:
        return "pay"
    if status == "decided":
        return END
    return "agent"


def sign_off(state: ClaimState) -> dict[str, Any]:
    """Wait for a handler to sign off a payout over the limit; the sign-off pays
    it."""
    decision = state["decision"]
    signed = interrupt({"claim_id": state["claim_id"], "payout": decision["payout"]})
    return {"status": "decided", "decision": {**decision, **signed}}


def pay(state: ClaimState) -> dict[str, Any]:
    """Pay the approved claim its payout; the backend treats a repeat as done."""
    claim = api.pay(state["claim_id"], state["decision"]["payout"])
    return {"status": claim["status"]}


def claim_graph(llm: BaseChatModel, instructions: str) -> ClaimGraph:
    """Build the claim agent's graph on its instructions, saving its progress
    after every step."""
    model_with_tools = llm.bind_tools(CLAIM_TOOLS)
    system = SystemMessage(instructions)

    def agent(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
        """Call the model with the conversation so far, recording its cost."""
        if state["model_calls"] >= MAX_MODEL_CALLS:
            raise ModelCallLimitExceeded(f"over {MAX_MODEL_CALLS} model calls")
        reply = model_with_tools.invoke([system, *state["messages"]])
        record_model_call(runtime.context, reply)
        return {"messages": [reply], "model_calls": state["model_calls"] + 1}

    builder = StateGraph(ClaimState, context_schema=ClaimContext)
    builder.add_node("check", check_claim, retry_policy=retry_policies())
    builder.add_node("agent", agent, retry_policy=retry_policies())
    builder.add_node("tools", ToolNode(CLAIM_TOOLS, handle_tool_errors=show_refusal))
    builder.add_node("sign_off", sign_off)
    builder.add_node("pay", pay)
    builder.add_edge(START, "check")
    builder.add_conditional_edges("check", after_check, ["agent", END])
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    builder.add_conditional_edges(
        "tools", after_tools, ["agent", "sign_off", "pay", END]
    )
    builder.add_edge("sign_off", END)
    builder.add_edge("pay", END)
    return builder.compile(checkpointer=connections.checkpointer())


def steps(message: BaseMessage) -> list[tuple[str, str]]:
    """Turn one message from the agent into the steps the dashboard shows."""
    if isinstance(message, ToolMessage):
        text = message.text
        if len(text) > STEP_TEXT_LIMIT:
            text = text[:STEP_TEXT_LIMIT] + "..."
        return [("tool_result", f"{message.name}: {text}")]
    found: list[tuple[str, str]] = []
    if message.text:
        found.append(("message", str(message.text)))
    if isinstance(message, AIMessage):
        found.extend(
            ("tool_call", f"{c['name']} {json.dumps(c['args'])}")
            for c in message.tool_calls
        )
    return found


def node_steps(node: str, update: Any) -> Iterator[tuple[str, str]]:
    """The steps one node's update shows on the claim."""
    if node == "__interrupt__":
        yield ("message", "Waiting for a handler's sign-off.")
        return
    for written in update if isinstance(update, list) else [update]:
        if node == "check":
            yield ("check", written["check"])
        for message in (written or {}).get("messages", []):
            yield from steps(message)
    if node == "pay":
        yield ("message", "Paid the approved payout.")
    if node == "sign_off":
        yield ("message", "Signed off and paid by the handler.")


def run_graph(
    graph: ClaimGraph,
    assignment: Assignment,
    claim_id: str,
    thread_id: str,
    inputs: Any,
) -> None:
    """Run a claim's thread until it ends or waits, recording every step and the
    time it worked as one work period.

    It runs in a fresh context, so even inside another graph's node it is a
    trace of its own in the claim's Langfuse session. A wait for a sign-off
    ends the period, and the resume is a period of its own.
    """
    started = clock()
    context = ClaimContext(claim_id, assignment.run_id)
    config = thread_config(thread_id, tuple(assignment.tags()))
    try:
        contextvars.Context().run(stream, graph, context, config, inputs)
    finally:
        api.record_work_period(
            claim_id,
            {
                "run_id": assignment.run_id,
                "started_at": started.isoformat(),
                "finished_at": clock().isoformat(),
            },
        )


def stream(
    graph: ClaimGraph, context: ClaimContext, config: RunnableConfig, inputs: Any
) -> None:
    """Stream a claim's thread, recording every step."""
    claim_id = context.claim_id
    for update in graph.stream(
        inputs,
        config,
        context=context,
        stream_mode="updates",
        durability="sync",
    ):
        for node, written in update.items():
            for kind, text in node_steps(node, written):
                api.record_step(claim_id, kind, text)


def first_input(claim_id: str) -> ClaimState:
    """The start of a claim's thread."""
    return {
        "messages": [HumanMessage(f"Please decide {claim_id}.")],
        "claim_id": claim_id,
        "model_calls": 0,
        "status": "in_progress",
        "decision": {},
        "check": "",
    }


def outcome(claim: dict[str, Any]) -> str:
    """Return one line on a claim that has a decision."""
    decision = claim["decision"]
    where = {
        "decided": "decided",
        "awaiting_signoff": "waiting for sign-off",
        "in_progress": "not paid yet",
    }
    return (
        f"{claim['claim_id']} {decision['decision']} ${decision['payout']:,.2f} "
        f"{where[claim['status']]}"
    )


def failure(claim: dict[str, Any], reason: str) -> str:
    """Return one line on a claim that failed and was released."""
    if claim["status"] == "needs_handler":
        return (
            f"{claim['claim_id']} failed ({reason}), left for a handler after "
            f"{claim['attempts']} attempts"
        )
    return (
        f"{claim['claim_id']} failed ({reason}), back in the queue "
        f"(attempt {claim['attempts']})"
    )


def release(claim: dict[str, Any], reason: str) -> str:
    """Put a claim that failed before its decision back, to start afresh."""
    connections.checkpointer().delete_thread(claim["thread_id"])
    released = api.release(claim["claim_id"], reason)
    return failure(released, reason)


def attempt(claim_id: str, start: Callable[[], None]) -> str:
    """Run a claim's thread and report back in one line.

    A rate limit or timeout that outlasts the claim graph's retries is raised
    with the claim still in progress, so whoever retries carries it on from its
    last saved step as the same attempt. A claim that fails with any other error
    before its decision goes back in the queue and starts afresh next time. A
    claim with a decision stays in progress until it is paid.
    """
    try:
        start()
        reason = "the agent finished without recording a decision"
    except PASSED_ON:
        raise
    except Exception as error:  # noqa: BLE001 any other failure releases the claim
        reason = f"{type(error).__name__}: {error}"[:REASON_LIMIT]
    claim = api.claim(claim_id)
    if claim["status"] == "in_progress" and claim["decision"] is None:
        return release(claim, reason)
    if claim["decision"] is None:
        return (
            f"{claim_id} failed before it started ({reason}), still {claim['status']}"
        )
    return outcome(claim)


def carry_on_input(graph: ClaimGraph, claim: dict[str, Any]) -> Any:
    """Where a claim in progress carries on: with the sign-off if it waited for
    one, from its last saved step, or from the start if it has none."""
    state = graph.get_state(thread_config(claim["thread_id"]))
    if state.interrupts:
        decision = claim["decision"]
        return Command(
            resume={
                "signed_off_by": decision["signed_off_by"],
                "signed_off_at": decision["signed_off_at"],
            }
        )
    if state.next:
        return None
    return first_input(claim["claim_id"])


def work(
    claim_id: str, assignment: Assignment, llm: BaseChatModel | None = None
) -> str:
    """Work one claim to its assignment and report back in one line.

    A claim in progress carries on as the same attempt; a waiting claim starts
    on a new thread. With keep_waiting False, a claim that stops to wait for a
    sign-off has its saved progress cleared, since nobody will resume it.
    """
    claim = api.claim(claim_id)
    if claim["status"] not in ("waiting", "in_progress") and not signed(claim):
        return f"{claim_id} is {claim['status']}, so there is nothing to work on"
    version = assignment.version

    def start() -> None:
        model = llm or connections.chat_model(
            version["model"], version["reasoning_effort"]
        )
        graph = claim_graph(model, version["instructions"])
        if claim["status"] == "waiting":
            thread_id = new_thread(claim_id)
            api.start_claim(claim_id, thread_id)
            inputs = first_input(claim_id)
        else:
            thread_id = claim["thread_id"]
            if signed(claim) and not graph.get_state(thread_config(thread_id)).next:
                return
            inputs = carry_on_input(graph, claim)
        run_graph(graph, assignment, claim_id, thread_id, inputs)
        waiting = graph.get_state(thread_config(thread_id)).interrupts
        if not assignment.keep_waiting and waiting:
            connections.checkpointer().delete_thread(thread_id)

    return attempt(claim_id, start)


def in_progress() -> list[dict[str, Any]]:
    """The claims left in progress: stopped partway, or signed off."""
    return [
        api.claim(c["claim_id"]) for c in api.claims() if c["status"] == "in_progress"
    ]


def signed(claim: dict[str, Any]) -> bool:
    """Whether a claim was signed off, and so paid by the sign-off."""
    return bool(claim["decision"] and claim["decision"]["signed_off_by"])


def signed_off() -> list[dict[str, Any]]:
    """The approvals signed off, whose threads may still wait at the sign-off."""
    decided = [
        api.claim(c["claim_id"])
        for c in api.claims()
        if c["status"] == "decided" and c["decision"]["decision"] == "approve"
    ]
    return [c for c in decided if signed(c)]
