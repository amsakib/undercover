"""The harness: runs the agents, saves their progress, and recovers when they stop.

The claim agent is a LangGraph graph that decides one claim, pays an approval,
and waits for a handler's sign-off when the backend asks for one. Its progress is
saved after every step, so a claim that is stopped partway, or signed off while
the agent was away, carries on from where it got to. The queue agent plans the run
and hands claims to `work_claim`; `run_queue` carries on with stopped claims
first, nudges the queue agent when it stops early and always closes the run.
"""

import atexit
import contextvars
import json
import os
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from functools import cache
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRetryMiddleware,
    wrap_tool_call,
)
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.exceptions import ModelError, ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.types import Command, RetryPolicy, interrupt
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

from agent import api
from agent.tools import (
    CLAIM_TOOLS,
    QUEUE_TOOLS,
    ClaimContext,
    RunContext,
    missed_claims,
)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
DEFAULT_EFFORT = "low"
NO_EFFORT = "none"
MODEL_TIMEOUT = 120
MAX_MODEL_CALLS = 30
RETRIES = 2
RETRY_DELAY = 2.0
RATE_LIMIT_RETRIES = 4
RATE_LIMIT_DELAY = 10.0
MAX_DELAY = 60.0
MAX_NUDGES = 2
STEP_TEXT_LIMIT = 1000
REASON_LIMIT = 200
SCHEMA = "undercover"
POOL_SIZE = 2

ClaimModels = Callable[[str], BaseChatModel | None]
ClaimGraph = CompiledStateGraph[Any, ClaimContext, Any, Any]


class RateLimitStop(Exception):
    """The model provider's rate limit outlasted the retries."""


class ModelCallLimitExceeded(Exception):
    """A claim agent made more model calls than any claim should need."""


class ClaimState(TypedDict):
    """What the claim agent's graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    model_calls: int
    status: str
    decision: dict[str, Any]


@cache
def rate_limiter(requests_per_minute: float) -> InMemoryRateLimiter:
    """Return the one rate limiter that every agent in this process shares."""
    return InMemoryRateLimiter(requests_per_second=requests_per_minute / 60)


def model_settings() -> dict[str, str]:
    """The model the agent uses and its reasoning effort, as a run records them.

    GPT-6 Luna with low effort by default; a model named in MODEL_NAME runs with
    no reasoning effort set, recorded as none.
    """
    name = os.getenv("MODEL_NAME")
    if name:
        return {"model": name, "reasoning_effort": NO_EFFORT}
    return {"model": DEFAULT_MODEL, "reasoning_effort": DEFAULT_EFFORT}


def model() -> ChatOpenAI:
    """Return the model in model_settings(), sharing the process's rate limiter."""
    settings = model_settings()
    effort = settings["reasoning_effort"]
    per_minute = os.getenv("MODEL_REQUESTS_PER_MINUTE")
    return ChatOpenAI(
        model=settings["model"],
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == NO_EFFORT else effort,
        timeout=MODEL_TIMEOUT,
        max_retries=0,
        rate_limiter=rate_limiter(float(per_minute)) if per_minute else None,
    )


@cache
def checkpointer() -> BaseCheckpointSaver[Any]:
    """The one checkpointer in this process: Supabase's when DATABASE_URL is set."""
    url = os.getenv("DATABASE_URL")
    if not url:
        return InMemorySaver()
    pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
        url,
        min_size=1,
        max_size=POOL_SIZE,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    )
    atexit.register(pool.close)
    with pool.connection() as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    saver = PostgresSaver(pool)
    saver.setup()
    return saver


def traced(session_id: str, run_id: int | None) -> RunnableConfig:
    """Trace a claim's thread in Langfuse under its own session, tagged with its
    run, when Langfuse's keys are set."""
    if not os.getenv("LANGFUSE_PUBLIC_KEY"):
        return {}
    metadata: dict[str, Any] = {"langfuse_session_id": session_id}
    if run_id is not None:
        metadata["langfuse_tags"] = [f"run-{run_id}"]
    return {"callbacks": [CallbackHandler()], "metadata": metadata}


def new_thread(claim_id: str) -> str:
    """Name a new thread for a claim, such as CLM-1001-3f2a9c1b."""
    return f"{claim_id}-{uuid4().hex[:8]}"


def thread_config(thread_id: str, run_id: int | None = None) -> RunnableConfig:
    """The config for one run of a claim's thread, traced in its session."""
    return {**traced(thread_id, run_id), "configurable": {"thread_id": thread_id}}


def clock() -> datetime:
    """The time now, in UTC."""
    return datetime.now(UTC)


def record_model_call(context: ClaimContext, reply: AIMessage) -> None:
    """Record one model call's tokens and its cost, as OpenRouter reports them."""
    usage = reply.usage_metadata or {"input_tokens": 0, "output_tokens": 0}
    api.record_model_call(
        context.claim_id,
        {
            "run_id": context.run_id,
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "cost": reply.response_metadata.get("token_usage", {}).get("cost", 0.0),
        },
    )


def rate_limited(error: Exception) -> bool:
    """Whether the model provider refused a request for its rate limit."""
    return isinstance(error, ModelRateLimitError)


def retryable(error: Exception) -> bool:
    """Whether another error from the model provider is worth retrying."""
    if isinstance(error, ModelError):
        return error.is_retryable and not rate_limited(error)
    return not isinstance(error, (api.Refused, ModelCallLimitExceeded))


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
    """Wait for a handler to sign off a payout over the limit."""
    decision = state["decision"]
    signed = interrupt({"claim_id": state["claim_id"], "payout": decision["payout"]})
    return {"status": "in_progress", "decision": {**decision, **signed}}


def pay(state: ClaimState) -> dict[str, Any]:
    """Pay the approved claim its payout; the backend treats a repeat as done."""
    claim = api.pay(state["claim_id"], state["decision"]["payout"])
    return {"status": claim["status"]}


def claim_graph(llm: BaseChatModel) -> ClaimGraph:
    """Build the claim agent's graph, saving its progress after every step."""
    model_with_tools = llm.bind_tools(CLAIM_TOOLS)
    instructions = SystemMessage(api.instructions("claim"))

    def agent(state: ClaimState, runtime: Runtime[ClaimContext]) -> dict[str, Any]:
        """Call the model with the conversation so far, recording its cost."""
        if state["model_calls"] >= MAX_MODEL_CALLS:
            raise ModelCallLimitExceeded(f"over {MAX_MODEL_CALLS} model calls")
        reply = model_with_tools.invoke([instructions, *state["messages"]])
        record_model_call(runtime.context, reply)
        return {"messages": [reply], "model_calls": state["model_calls"] + 1}

    builder = StateGraph(ClaimState, context_schema=ClaimContext)
    builder.add_node("agent", agent, retry_policy=retry_policies())
    builder.add_node("tools", ToolNode(CLAIM_TOOLS, handle_tool_errors=show_refusal))
    builder.add_node("sign_off", sign_off)
    builder.add_node("pay", pay)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", END])
    builder.add_conditional_edges(
        "tools", after_tools, ["agent", "sign_off", "pay", END]
    )
    builder.add_edge("sign_off", "pay")
    builder.add_edge("pay", END)
    return builder.compile(checkpointer=checkpointer())


class RateLimitRetryMiddleware(ModelRetryMiddleware):
    """Retries the model after a rate limit, with its own longer backoff."""


@wrap_tool_call
def backend_refusals(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage | Command],
) -> ToolMessage | Command:
    """Show the agent why the backend refused a tool call, so it can carry on."""
    try:
        return handler(request)
    except api.Refused as refusal:
        call = request.tool_call
        return ToolMessage(str(refusal), tool_call_id=call["id"], name=call["name"])


def middleware() -> list[AgentMiddleware[Any, Any, Any]]:
    """The queue agent's middleware: retries, rate limits with a longer backoff,
    and refusals shown to the agent."""
    return [
        RateLimitRetryMiddleware(
            max_retries=RATE_LIMIT_RETRIES,
            retry_on=rate_limited,
            on_failure="error",
            initial_delay=RATE_LIMIT_DELAY,
            max_delay=MAX_DELAY,
        ),
        ModelRetryMiddleware(
            max_retries=RETRIES,
            retry_on=retryable,
            on_failure="error",
            initial_delay=RETRY_DELAY,
            max_delay=MAX_DELAY,
        ),
        backend_refusals,
    ]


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
        for message in (written or {}).get("messages", []):
            yield from steps(message)
    if node == "pay":
        yield ("message", "Paid the approved payout.")


def run_graph(
    graph: ClaimGraph, context: ClaimContext, thread_id: str, inputs: Any
) -> None:
    """Run a claim's thread until it ends or waits, recording every step and the
    time it worked as one work period.

    It runs in a fresh context, so even inside another graph's node it is a
    trace of its own in the claim's Langfuse session. A wait for a sign-off
    ends the period, and the resume is a period of its own.
    """
    started = clock()
    try:
        contextvars.Context().run(stream, graph, context, thread_id, inputs)
    finally:
        api.record_work_period(
            context.claim_id,
            {
                "run_id": context.run_id,
                "started_at": started.isoformat(),
                "finished_at": clock().isoformat(),
            },
        )


def stream(
    graph: ClaimGraph, context: ClaimContext, thread_id: str, inputs: Any
) -> None:
    """Stream a claim's thread, recording every step."""
    claim_id = context.claim_id
    for update in graph.stream(
        inputs,
        thread_config(thread_id, context.run_id),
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


def release(claim: dict[str, Any], reason: str, counts_as_attempt: bool) -> str:
    """Put a claim that failed before its decision back, to start afresh."""
    checkpointer().delete_thread(claim["thread_id"])
    released = api.release(claim["claim_id"], reason, counts_as_attempt)
    return failure(released, reason)


def attempt(claim_id: str, start: Callable[[], None]) -> str:
    """Run a claim's thread and report back in one line.

    A claim that fails with an error before its decision goes back in the queue
    and starts afresh next time. A rate limit that outlasts the retries puts it
    back without counting an attempt and raises RateLimitStop. A claim with a
    decision stays in progress, and the next run carries on with it.
    """
    try:
        start()
        reason = "the agent finished without recording a decision"
    except ModelRateLimitError as error:
        reason = f"the model provider's rate limit: {error}"[:REASON_LIMIT]
        claim = api.claim(claim_id)
        if claim["status"] == "in_progress" and claim["decision"] is None:
            release(claim, reason, counts_as_attempt=False)
        raise RateLimitStop(
            f"{claim_id} stopped by the model provider's rate limit, back in the "
            "queue (no attempt counted)"
        ) from error
    except Exception as error:  # noqa: BLE001 any failure must release the claim
        reason = f"{type(error).__name__}: {error}"[:REASON_LIMIT]
    claim = api.claim(claim_id)
    if claim["status"] == "in_progress" and claim["decision"] is None:
        return release(claim, reason, counts_as_attempt=True)
    if claim["decision"] is None:
        return (
            f"{claim_id} failed before it started ({reason}), still {claim['status']}"
        )
    return outcome(claim)


def work_claim(
    claim_id: str, llm: BaseChatModel | None = None, run_id: int | None = None
) -> str:
    """Work one waiting claim on a new thread and report back in one line."""
    status = api.claim(claim_id)["status"]
    if status != "waiting":
        return f"{claim_id} is {status}, not waiting, so it was not worked"
    thread_id = new_thread(claim_id)

    def start() -> None:
        graph = claim_graph(llm or model())
        api.start_claim(claim_id, thread_id)
        run_graph(
            graph, ClaimContext(claim_id, run_id), thread_id, first_input(claim_id)
        )

    return attempt(claim_id, start)


def resume_claim(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Carry on with a claim in progress from its last saved step.

    A claim signed off while it waited is resumed with the sign-off; one stopped
    partway carries on from its last step; one with no saved step starts its
    thread. None of these counts as a new attempt.
    """
    claim = api.claim(claim_id)
    if claim["status"] != "in_progress":
        return f"{claim_id} is {claim['status']}, so there is nothing to carry on with"
    thread_id = claim["thread_id"]

    def start() -> None:
        graph = claim_graph(llm or model())
        state = graph.get_state(thread_config(thread_id))
        if state.interrupts:
            decision = claim["decision"]
            inputs: Any = Command(
                resume={
                    "signed_off_by": decision["signed_off_by"],
                    "signed_off_at": decision["signed_off_at"],
                }
            )
        elif state.next:
            inputs = None
        else:
            inputs = first_input(claim_id)
        run_graph(graph, ClaimContext(claim_id, None), thread_id, inputs)

    return attempt(claim_id, start)


def in_progress() -> list[dict[str, Any]]:
    """The claims left in progress: stopped partway, or signed off."""
    return [
        api.claim(c["claim_id"]) for c in api.claims() if c["status"] == "in_progress"
    ]


def signed_off() -> list[dict[str, Any]]:
    """The claims signed off and waiting for the agent to pay them."""
    return [
        c for c in in_progress() if c["decision"] and c["decision"]["signed_off_by"]
    ]


def carry_on(
    claims: list[dict[str, Any]], claim_llm: ClaimModels = lambda _: None
) -> list[str]:
    """Carry on with each claim, one line on each."""
    return [resume_claim(c["claim_id"], claim_llm(c["claim_id"])) for c in claims]


def nudge(run: RunContext) -> str:
    """Tell the queue agent what it has left undone."""
    missed = missed_claims(run)
    if missed:
        return (
            f"You stopped before finishing. These claims are waiting within the "
            f"cap: {', '.join(missed)}. Work them, then call finish_run."
        )
    return "You stopped before finishing. Call finish_run with your summary."


def supervise(llm: BaseChatModel | None, run: RunContext) -> str | None:
    """Run the queue agent, nudging it when it stops early.

    Return None once it has finished the run, or why it stopped without finishing.
    """
    agent = create_agent(
        llm or model(),
        tools=QUEUE_TOOLS,
        system_prompt=api.instructions("queue"),
        middleware=middleware(),
        context_schema=RunContext,
        checkpointer=InMemorySaver(),
    )
    thread_id = f"run-{run.run_id}"
    config: RunnableConfig = {
        **traced(thread_id, run.run_id),
        "configurable": {"thread_id": thread_id},
    }
    message = (
        f"Please work the queue. This run may start up to {run.claim_limit} claims."
    )
    for _ in range(MAX_NUDGES + 1):
        agent.invoke(
            {"messages": [{"role": "user", "content": message}]}, config, context=run
        )
        if run.finished:
            return None
        message = nudge(run)
    return f"The queue agent stopped without finishing. {message}"


def outcomes(claim_ids: list[str]) -> str:
    """One line on where each claim ended up."""
    lines = []
    for claim_id in claim_ids:
        claim = api.claim(claim_id)
        if claim["decision"]:
            lines.append(outcome(claim))
        else:
            lines.append(f"{claim_id} {claim['status'].replace('_', ' ')}")
    return "\n".join(lines)


def finish_stopped(stopped: dict[str, Any], run_id: int) -> None:
    """Close a run that was stopped, with where each of its claims ended up."""
    claim_ids = list(
        dict.fromkeys(t["claim_id"] for t in stopped["todos"] if t["claim_id"])
    )
    summary = f"Stopped before it finished; finished by run {run_id}."
    api.finish_run(stopped["run_id"], f"{summary}\n{outcomes(claim_ids)}".strip())


def run_queue(
    claim_limit: int,
    llm: BaseChatModel | None = None,
    claim_llm: ClaimModels = lambda _: None,
) -> dict[str, Any]:
    """Work the queue, starting at most claim_limit claims, and return the run.

    The run first carries on with every claim left in progress and closes a run
    that was stopped. However the queue agent stops, the run is closed with a
    summary.
    """

    def work(claim_id: str) -> str:
        line = work_claim(claim_id, claim_llm(claim_id), run.run_id)
        print(line, flush=True)
        return line

    stopped = api.latest_run()
    run = RunContext(api.start_run(claim_limit)["run_id"], claim_limit, work)
    try:
        for line in carry_on(in_progress(), claim_llm):
            print(line, flush=True)
        if stopped and stopped["status"] == "running":
            finish_stopped(stopped, run.run_id)
        reason = supervise(llm, run)
    except (RateLimitStop, ModelRateLimitError) as error:
        reason = f"Stopped by the model provider's rate limit: {error}"
    except Exception as error:  # noqa: BLE001 a failed run must still be closed
        reason = f"Stopped by an error: {type(error).__name__}: {error}"
    if reason is None:
        return api.run(run.run_id)
    return api.finish_run(run.run_id, f"{reason}\n{outcomes(run.started)}".strip())
