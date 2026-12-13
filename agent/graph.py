"""The claim agent's graph: its state, its nodes and the edges between them.

Before each call to a model it asks the app whether a handler has stopped the claim,
so a stop never comes between a decision and its payment.

The graph first has the claim checked for hidden instructions, then the model
decides it with its tools, and an approval up to the limit is paid. A payout
over the limit, or a payment the Gateway refuses, pauses for a handler's
answer: a sign-off pays it, and the thread then finishes without paying; a claim
sent back goes to the model again with the handler's note. Nobody signs off an
evaluation's copy, so its work ends there instead. With a memory store,
the model can search the customer's memory, and the decision is saved to it as
the last step, once nothing can change it.
"""

import logging
from collections.abc import Hashable
from typing import Annotated, Any, TypedDict

from langchain_core.exceptions import ModelError, ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from langgraph.types import RetryPolicy, interrupt

from agent import api, check, connections, memory, tools
from agent.mcp_calls import GatewayRefused
from agent.tools import CLAIM_TOOLS, ClaimContext

logger = logging.getLogger(__name__)

MAX_MODEL_CALLS = 30
RETRIES = 2
RETRY_DELAY = 2.0
RATE_LIMIT_RETRIES = 4
RATE_LIMIT_DELAY = 10.0
MAX_DELAY = 60.0

ClaimGraph = CompiledStateGraph[Any, ClaimContext, Any, Any]


class ModelCallLimitExceeded(Exception):
    """A claim agent made more model calls than any claim should need."""


class Stopped(Exception):
    """A handler stopped the claim, so its work ends here until it's resumed."""


class ClaimState(TypedDict):
    """What the claim agent's graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    model_calls: int
    status: str
    decision: dict[str, Any]
    check: str
    memory: str


def first_input(claim_id: str, note: HumanMessage | None) -> ClaimState:
    """The start of a claim's thread, with the note on its last decision if a
    handler sent that back."""
    asked = HumanMessage(f"Please decide {claim_id}.")
    return {
        "messages": [asked] if note is None else [asked, note],
        "claim_id": claim_id,
        "model_calls": 0,
        "status": "in_progress",
        "decision": {},
        "check": "",
        "memory": "",
    }


def stop_if_asked(context: ClaimContext) -> None:
    """End the claim's work before its next model call if a handler stopped it."""
    if api.stop_asked(context.claim_id):
        raise Stopped(context.claim_id)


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
        error, (api.Refused, ModelCallLimitExceeded, Stopped, check.Unreadable)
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
    """Show the agent why the app, the context layer or the Gateway refused a
    tool call, so it can carry on."""
    return str(refusal)


def check_claim(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
    """Screen the claim before the claim agent's model sees it, recording each
    attempt's cost; a flagged claim is referred with the check's reason."""
    context = runtime.context
    screening = check.screen(
        tools.claim_text(api.claim(context.claim_id)),
        lambda: stop_if_asked(context),
        lambda reply: record_model_call(context, reply),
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


def after_tools(state: ClaimState, runtime: Runtime[ClaimContext]) -> str:
    """Pay an approval or wait for its sign-off, finish with any other decision,
    or go back to the model."""
    if not state["decision"]:
        return "agent"
    if state["status"] == "in_progress":
        return "pay"
    return wait_or_finish(state, runtime)


def wait_or_finish(state: ClaimState, runtime: Runtime[ClaimContext]) -> str:
    """Wait for a sign-off the claim needs, unless it's an evaluation's copy,
    which nobody signs off; or finish."""
    if state["status"] == "awaiting_signoff" and not runtime.context.evaluation:
        return "sign_off"
    return "finish"


def remember(store: BaseStore, claim_id: str, decision: dict[str, Any]) -> str:
    """Save the decided claim and its decision to the customer's memory, and
    return what was saved; a store that can't be reached is logged and nothing
    is saved."""
    try:
        return memory.save(store, api.claim(claim_id), decision)
    except memory.UNREACHABLE as error:
        logger.warning("Nothing saved to memory for %s: %s", claim_id, error)
        return ""


def sign_off(state: ClaimState) -> dict[str, Any]:
    """Wait for a handler's answer. A sign-off has paid the payout. A note that
    sends the decision back goes to the model, with the decision forgotten so
    nothing can pay it, and the model's full allowance of calls."""
    decision = state["decision"]
    answer = interrupt({"claim_id": state["claim_id"], "payout": decision["payout"]})
    if "note" in answer:
        return {
            "messages": [answer["note"]],
            "status": "in_progress",
            "decision": {},
            "model_calls": 0,
        }
    return {"status": "decided", "decision": {**decision, **answer}}


def after_sign_off(state: ClaimState) -> str:
    """Finish a claim signed off, or have the model decide one sent back."""
    return "finish" if state["decision"] else "agent"


def pay(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
    """Pay the approved claim its payout on the claim's route; the backend treats
    a repeat as done. A payment the Gateway refuses waits for a sign-off."""
    context = runtime.context
    try:
        claim = tools.pay(context, state["decision"]["payout"])
    except GatewayRefused as refusal:
        claim = api.hold_for_sign_off(context.claim_id, str(refusal))
    return {"status": claim["status"]}


def claim_graph(
    llm: BaseChatModel, instructions: str, store: BaseStore | None = None
) -> ClaimGraph:
    """Build the claim agent's graph on its instructions, saving its progress
    after every step; with a store, the model searches the customer's memory and
    each finished decision is saved to it."""
    claim_tools = CLAIM_TOOLS + ([tools.search_memory] if store else [])
    model_with_tools = llm.bind_tools(claim_tools)
    system = SystemMessage(instructions)

    def agent(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
        """Call the model with the conversation so far, recording its cost."""
        stop_if_asked(runtime.context)
        if state["model_calls"] >= MAX_MODEL_CALLS:
            raise ModelCallLimitExceeded(f"over {MAX_MODEL_CALLS} model calls")
        reply = model_with_tools.invoke([system, *state["messages"]])
        record_model_call(runtime.context, reply)
        return {"messages": [reply], "model_calls": state["model_calls"] + 1}

    builder = StateGraph(ClaimState, context_schema=ClaimContext)
    builder.add_node("check", check_claim, retry_policy=retry_policies())
    builder.add_node("agent", agent, retry_policy=retry_policies())
    builder.add_node("tools", ToolNode(claim_tools, handle_tool_errors=show_refusal))
    builder.add_node("sign_off", sign_off)
    builder.add_node("pay", pay)
    builder.add_edge(START, "check")
    builder.add_conditional_edges("check", after_check, ["agent", END])
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    finish = END if store is None else "remember"
    waiting: dict[Hashable, str] = {"sign_off": "sign_off", "finish": finish}
    builder.add_conditional_edges(
        "tools", after_tools, {"agent": "agent", "pay": "pay", **waiting}
    )
    builder.add_conditional_edges("pay", wait_or_finish, waiting)
    builder.add_conditional_edges(
        "sign_off", after_sign_off, {"agent": "agent", "finish": finish}
    )
    if store is not None:

        def remember_decision(
            state: ClaimState, runtime: Runtime[ClaimContext]
        ) -> dict[str, Any]:
            """Save the decision to the customer's memory, once."""
            saved = remember(store, runtime.context.claim_id, state["decision"])
            return {"memory": saved}

        builder.add_node("remember", remember_decision)
        builder.add_edge("remember", END)
    return builder.compile(checkpointer=connections.checkpointer(), store=store)
