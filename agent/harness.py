"""The harness: runs the claim agent, saves its progress, and recovers when it stops.

The claim agent's graph is in `graph.py`. Its progress is saved after every
step, so a claim that is stopped partway, or signed off while the agent was
away, carries on from where it got to. `work` is the one way in: the
dispatcher, the command line and the agent's service all call it.
"""

import contextvars
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from agent import api, connections, tools
from agent.graph import ClaimGraph, claim_graph, first_input
from agent.steps import node_steps
from agent.tools import ClaimContext

REASON_LIMIT = 200
PASSED_ON = (ModelRateLimitError, ModelTimeoutError)


@dataclass(frozen=True)
class Assignment:
    """What a claim agent works to: its run and round, if any, whether a claim
    that stops for a sign-off keeps waiting, and the configuration's version."""

    run_id: int | None
    round_id: int | None
    keep_waiting: bool
    version: dict[str, Any]

    def tags(self) -> list[str]:
        """The run and round to tag the claim's trace with."""
        found = [] if self.run_id is None else [f"run-{self.run_id}"]
        return found + ([] if self.round_id is None else [f"round-{self.round_id}"])


def current_assignment() -> Assignment:
    """Work a claim outside any run, on the current version, keeping it waiting
    for a sign-off."""
    return Assignment(None, None, True, api.current_version())


def model_settings(version: dict[str, Any]) -> dict[str, str]:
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


def run_graph(
    graph: ClaimGraph,
    assignment: Assignment,
    context: ClaimContext,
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
    config = thread_config(thread_id, tuple(assignment.tags()))
    try:
        contextvars.Context().run(stream, graph, context, config, inputs)
    finally:
        api.record_work_period(
            context.claim_id,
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
            for kind, text, detail in node_steps(node, written, context.route):
                api.record_step(claim_id, kind, text, detail)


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
        context = tools.claim_context(
            claim, assignment.run_id, version["version"], tools.chosen_route()
        )
        store = None if context.evaluation else connections.memory_store()
        graph = claim_graph(model, version["instructions"], store)
        if claim["status"] == "waiting":
            thread_id = new_thread(claim_id)
            api.start_claim(claim_id, thread_id)
            inputs = first_input(claim_id)
        else:
            thread_id = claim["thread_id"]
            if signed(claim) and not graph.get_state(thread_config(thread_id)).next:
                return
            inputs = carry_on_input(graph, claim)
        run_graph(graph, assignment, context, thread_id, inputs)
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
