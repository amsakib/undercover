"""The harness: runs the claim agent, saves its progress, and recovers when it stops.

The claim agent's graph is in `graph.py`. Its progress is saved after every
step, so a claim that is stopped partway carries on from where it got to. There
are two ways in: `work`, for the dispatcher and the command line, and
`paused_work` then `resume`, for a claim paused until a handler answers.
"""

import contextvars
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, StateSnapshot

from agent import api, connections, review, tools
from agent.graph import ClaimGraph, claim_graph, first_input
from agent.heartbeat import heartbeat
from agent.steps import node_steps
from agent.tools import ClaimContext

REASON_LIMIT = 200
PASSED_ON = (ModelRateLimitError, ModelTimeoutError)
ANSWERED = ("decided", "sent_back")

# Set when the agent is stopping, so a claim cut off by that isn't a failed attempt
stopping = threading.Event()


@dataclass(frozen=True)
class Assignment:
    """What a claim agent works to: its run and round, if any, and the
    configuration's version."""

    run_id: int | None
    round_id: int | None
    version: dict[str, Any]

    def tags(self) -> list[str]:
        """The run and round to tag the claim's trace with."""
        found = [] if self.run_id is None else [f"run-{self.run_id}"]
        return found + ([] if self.round_id is None else [f"round-{self.round_id}"])


def current_assignment() -> Assignment:
    """Work a claim outside any run, on the current version."""
    return Assignment(None, None, api.current_version())


class CannotResume(Exception):
    """A claim isn't paused, or no handler has answered it yet."""


@dataclass(frozen=True)
class ClaimWork:
    """One claim ready to be worked: its record, what it is worked to, the
    context its tools share, and its graph."""

    claim: dict[str, Any]
    assignment: Assignment
    context: ClaimContext
    graph: ClaimGraph

    def saved(self) -> StateSnapshot:
        """Where the claim's thread has got to."""
        return self.graph.get_state(thread_config(self.claim["thread_id"]))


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


def run_graph(work: ClaimWork, thread_id: str, inputs: Any) -> None:
    """Run a claim's thread until it ends or waits, recording every step and the
    time it worked as one work period.

    It runs in a fresh context, so even inside another graph's node it is a
    trace of its own in the claim's Langfuse session. A wait for a sign-off
    ends the period, and the resume is a period of its own.
    """
    started = clock()
    config = thread_config(thread_id, tuple(work.assignment.tags()))
    try:
        contextvars.Context().run(stream, work.graph, work.context, config, inputs)
    finally:
        api.record_work_period(
            work.context.claim_id,
            {
                "run_id": work.assignment.run_id,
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
    last saved step as the same attempt. So is a claim cut off because the agent is
    stopping, for the next dispatch. A claim that fails with any other error before
    its decision goes back in the queue and starts afresh next time. A claim with a
    decision stays in progress until it is paid.
    """
    try:
        start()
        reason = "the agent finished without recording a decision"
    except Exception as error:
        if stopping.is_set():
            return f"{claim_id} stays in progress, since the agent is stopping"
        if isinstance(error, PASSED_ON):
            raise
        reason = f"{type(error).__name__}: {error}"[:REASON_LIMIT]
    claim = api.claim(claim_id)
    if claim["status"] == "in_progress" and claim["decision"] is None:
        return release(claim, reason)
    if claim["decision"] is None:
        return (
            f"{claim_id} failed before it started ({reason}), still {claim['status']}"
        )
    return outcome(claim)


def ready(
    claim: dict[str, Any], assignment: Assignment, llm: BaseChatModel | None
) -> ClaimWork:
    """Build what a claim is worked with: the version's model, the context and
    the graph. An evaluation's copy has no memory."""
    version = assignment.version
    model = llm or connections.chat_model(version["model"], version["reasoning_effort"])
    context = tools.claim_context(
        claim, assignment.run_id, version["version"], tools.chosen_route()
    )
    store = None if context.evaluation else connections.memory_store()
    graph = claim_graph(model, version["instructions"], store)
    return ClaimWork(claim, assignment, context, graph)


def start(work: ClaimWork) -> None:
    """Start a waiting claim on a new thread."""
    claim_id = work.claim["claim_id"]
    thread_id = new_thread(claim_id)
    api.start_claim(claim_id, thread_id)
    run_graph(work, thread_id, first_input(claim_id, review.note(work.claim)))


def carry_on(work: ClaimWork) -> None:
    """Carry on a claim in progress from its last saved step, or from the start
    if it has none.

    One sent back with a note the model hasn't read is resumed from its pause,
    which a claim stopped just before it reaches first. A claim stopped earlier
    than that has no pause to answer, so it starts afresh with the note.
    """
    claim_id, thread_id = work.claim["claim_id"], work.claim["thread_id"]
    state = work.saved()
    note = review.note(work.claim)
    if note is None or note.id in {m.id for m in state.values.get("messages", [])}:
        inputs = None if state.next else first_input(claim_id, note)
    elif "sign_off" in state.next:
        if not state.interrupts:
            run_graph(work, thread_id, None)
        inputs = Command(resume=review.answer(work.claim))
    else:
        connections.checkpointer().delete_thread(thread_id)
        inputs = first_input(claim_id, note)
    run_graph(work, thread_id, inputs)


def work(
    claim_id: str, assignment: Assignment, llm: BaseChatModel | None = None
) -> str:
    """Work one claim to its assignment and report back in one line: a waiting
    claim starts on a new thread, and one in progress or sent back carries on as
    the same attempt. A claim the agent is resuming is left alone."""
    claim = api.claim(claim_id)
    if claim["being_resumed"]:
        return f"{claim_id} is being resumed, so it is left alone"
    if claim["status"] == "sent_back":
        try:
            claim = api.take_sent_back_claim(claim_id, "dispatch")
        except api.Refused as refusal:
            return f"{claim_id} is left alone: {refusal}"
    begin = {"waiting": start, "in_progress": carry_on}.get(claim["status"])
    if begin is None:
        return f"{claim_id} is {claim['status']}, so there is nothing to work on"
    return attempt(claim_id, lambda: begin(ready(claim, assignment, llm)))


def paused_work(claim_id: str, llm: BaseChatModel | None = None) -> ClaimWork:
    """A paused claim that a handler has answered, ready to resume outside any
    run on the current version, and taken if it was sent back; or CannotResume,
    with the reason."""
    claim = api.claim(claim_id)
    found = ready(claim, current_assignment(), llm)
    if not claim["thread_id"] or not found.saved().interrupts:
        raise CannotResume(f"{claim_id} isn't paused")
    if claim["status"] not in ANSWERED:
        raise CannotResume(f"{claim_id} is {claim['status']}, so it can't be resumed")
    if claim["status"] == "sent_back":
        try:
            api.take_sent_back_claim(claim_id, "resume")
        except api.Refused as refusal:
            raise CannotResume(str(refusal)) from refusal
    return found


def resume(work: ClaimWork) -> str:
    """Resume a paused claim with the handler's answer and report back in one
    line, telling the app each minute that it is still going."""
    claim = work.claim
    claim_id, answer = claim["claim_id"], Command(resume=review.answer(claim))
    with heartbeat(lambda: api.record_claim_heartbeat(claim_id)):
        return attempt(claim_id, lambda: run_graph(work, claim["thread_id"], answer))


def in_progress() -> list[dict[str, Any]]:
    """The claims left in progress, stopped partway."""
    return [
        api.claim(c["claim_id"]) for c in api.claims() if c["status"] == "in_progress"
    ]
