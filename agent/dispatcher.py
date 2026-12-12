"""The dispatcher: works a run's claims with up to N claim agents at once.

A LangGraph graph with no model, as in the team's lab. `list_claims` reads the
claims the backend chose for the run, `fan_out` sends each one to `work_claim`
with `Send`, and `max_concurrency` caps how many are worked at once. Each claim is
worked through `harness.work` on its own thread with its own saved progress, so
the dispatcher saves none of its own: the next dispatch carries on what a stopped
one left in progress. `finish_run` closes the run once every claim is done.
"""

import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, Send

from agent import api, harness

RETRIES = 3
RETRY_DELAY = 30.0
MAX_DELAY = 120.0


class ClaimJob(TypedDict):
    """One claim for a claim agent to work, to its run's assignment."""

    claim_id: str
    assignment: harness.Assignment


class Dispatch(TypedDict):
    """A run of the dispatcher: its claims, what each claim agent works to, and
    one line on each claim."""

    run_id: int
    claims: list[str]
    assignment: harness.Assignment
    results: Annotated[list[str], operator.add]


def list_claims(state: Dispatch) -> dict[str, Any]:
    """The run's claims and its version of the configuration, with the model the run
    records."""
    run = api.run(state["run_id"])
    used = {name: run[name] for name in ("model", "reasoning_effort")}
    return {
        "claims": [c["claim_id"] for c in run["claims"]],
        "assignment": harness.Assignment(
            run_id=run["run_id"],
            round_id=run["round_id"],
            version=api.version(run["version"]) | used,
        ),
    }


def fan_out(state: Dispatch) -> list[Send] | str:
    """Send each claim to a claim agent of its own, with the run's version, or close a
    run that has no claims."""
    return [
        Send(
            "work_claim",
            ClaimJob(claim_id=claim_id, assignment=state["assignment"]),
        )
        for claim_id in state["claims"]
    ] or "finish_run"


def work_claim(state: ClaimJob) -> dict[str, Any]:
    """Work one claim, and once more if it failed and went back to the queue."""
    claim_id, assignment = state["claim_id"], state["assignment"]
    lines = [harness.work(claim_id, assignment)]
    if api.claim(claim_id)["status"] == "waiting":
        lines.append(harness.work(claim_id, assignment))
    return {"results": lines}


def left_in_progress(state: ClaimJob) -> dict[str, Any]:
    """Leave a claim whose rate limits or timeouts outlasted the retries in
    progress, for the next dispatch to carry on."""
    return {"results": [f"{state['claim_id']} left in progress for the next dispatch"]}


def finish_run(state: Dispatch) -> dict[str, Any]:
    """Close the run once every claim is done."""
    api.finish_run(state["run_id"])
    return {}


def dispatcher() -> Any:
    """Build the dispatcher's graph."""
    builder = StateGraph(Dispatch)
    builder.add_node("list_claims", list_claims)
    builder.add_node(
        "work_claim",
        work_claim,
        input_schema=ClaimJob,
        retry_policy=RetryPolicy(
            initial_interval=RETRY_DELAY,
            max_interval=MAX_DELAY,
            max_attempts=RETRIES + 1,
            jitter=False,
            retry_on=harness.PASSED_ON,
        ),
        error_handler=left_in_progress,
    )
    builder.add_node("finish_run", finish_run, defer=True)
    builder.add_edge(START, "list_claims")
    builder.add_conditional_edges("list_claims", fan_out, ["work_claim", "finish_run"])
    builder.add_edge("work_claim", "finish_run")
    builder.add_edge("finish_run", END)
    return builder.compile()


def dispatch(run: dict[str, Any]) -> dict[str, Any]:
    """Work a run's claims, at most its concurrency at once, and return the run. An
    error stops the run, and no other, before it's raised."""
    run_id = run["run_id"]
    try:
        dispatcher().invoke(
            {"run_id": run_id, "claims": [], "results": []},
            {"max_concurrency": run["concurrency"]},
        )
    except Exception as error:
        api.fail_run(run_id, harness.why(error))
        raise
    return api.run(run_id)
