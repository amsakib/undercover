"""The Copilot's own tools, each acting as the handler it's working for.

The lookups read what the dashboard shows, or wait for the agent's work to end. The
actions do what its buttons do, when the handler asks for it. A sign-off pays, so its
tool only checks it and prepares the card for the handler to confirm; the graph signs
off once they have.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain.tools import ToolRuntime, tool
from pydantic import SecretStr

from agent.api import Refused
from agent.context_tools import CONTEXT_TOOLS, ToolContext
from agent.copilot import api, criteria, waiting
from agent.copilot.needs import needs_a_handler

STEP_TEXT_LIMIT = 400
RUN_FIELDS = (
    "run_id",
    "status",
    "stop_reason",
    "concurrency",
    "model",
    "version",
    "started_at",
    "finished_at",
    "cost",
    "seconds",
)

Kind = Literal["claims", "customers", "work", "context", "memory", "action"]


@dataclass
class CopilotContext(ToolContext):
    """The handler the Copilot is working for, their sign-in, which is never saved or
    shown, and the conversation's turn, with when it started on the clock that
    waiting goes by."""

    sign_in: SecretStr = field(repr=False)
    handler: dict[str, Any]
    conversation_id: str
    turn_id: int
    started: float


def pick(record: dict[str, Any], *names: str) -> dict[str, Any]:
    """Some of a record's fields."""
    return {name: record[name] for name in names}


def as_text(found: Any) -> str:
    """A tool's answer as the model reads it."""
    return json.dumps(found, ensure_ascii=False)


@tool
def get_queue(runtime: ToolRuntime[CopilotContext]) -> str:
    """Get the claims queue: where each claim stands, its customer and decision, and
    which claims need a handler."""
    claims = api.claims(runtime.context.sign_in)
    shown = [{k: v for k, v in c.items() if k != "thread_id"} for c in claims]
    return as_text({"needs_a_handler": needs_a_handler(claims), "claims": shown})


@tool
def get_claim(claim_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get a claim in full: the story, items and documents, its decision with the
    reason, its payment, and any decision sent back with the note."""
    claim = api.claim(runtime.context.sign_in, claim_id)
    return as_text({k: v for k, v in claim.items() if k != "thread_id"})


@tool
def get_claim_steps(claim_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get the steps the UnderCover Agent took on a claim, in order."""
    steps = api.claim_steps(runtime.context.sign_in, claim_id)
    return as_text(
        [
            pick(step, "kind", "at") | {"text": step["text"][:STEP_TEXT_LIMIT]}
            for step in steps
        ]
    )


@tool
def find_customers(name: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Find customers by any part of their name."""
    return as_text(api.find_customers(runtime.context.sign_in, name))


@tool
def get_customer(customer_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get a customer: who they are, their policies, their earlier claims and their
    claims in the queue."""
    return as_text(api.customer(runtime.context.sign_in, customer_id))


@tool
def get_policy(policy_id: str, runtime: ToolRuntime[CopilotContext]) -> str:
    """Get a policy: the plan, add-ons, trip dates and travelers."""
    return as_text(api.policy(runtime.context.sign_in, policy_id))


@tool
def get_latest_dispatch(runtime: ToolRuntime[CopilotContext]) -> str:
    """Get the latest dispatch with its summary and each of its claims."""
    run = api.latest_dispatch(runtime.context.sign_in)
    if run is None:
        return "There hasn't been a dispatch yet."
    claims = [pick(c, "claim_id", "status", "decision") for c in run["claims"]]
    return as_text(pick(run, *RUN_FIELDS, "summary") | {"claims": claims})


@tool
def list_evaluations(runtime: ToolRuntime[CopilotContext]) -> str:
    """List the evaluations, newest first, with their measures. accuracy is the share
    of claims with the right decision and payout, and straight_through the share not
    referred to a handler."""
    found = api.evaluations(runtime.context.sign_in)
    fields = (*RUN_FIELDS, "eval_set", "tiny", "measures")
    return as_text([pick(run, *fields) for run in found])


def measures_of(context: CopilotContext, run_id: int) -> dict[str, Any]:
    """An evaluation's measures, read from the list, which has no handler's decision."""
    found = api.evaluations(context.sign_in)
    return next(run["measures"] for run in found if run["run_id"] == run_id)


def still_going(run_id: int) -> str:
    """What a wait that ran out of time says."""
    return (
        f"Run {run_id} is still going, and this stopped waiting for it. Follow a "
        "dispatch on the Claims page and an evaluation on the Performance page."
    )


@tool
def wait_for_run(run_id: int, runtime: ToolRuntime[CopilotContext]) -> str:
    """Wait for a dispatch or an evaluation to end, by the run_id it was started with,
    and get how it went: after a dispatch, its summary and what needs a handler, and
    after an evaluation, its measures. Call it once. It may take 15 minutes."""
    context = runtime.context
    kind = api.run(context.sign_in, run_id)["kind"]
    run = waiting.ended_run(context.sign_in, run_id, context.started)
    if run is None:
        return still_going(run_id)
    went = pick(run, *RUN_FIELDS)
    if kind == "evaluation":
        return as_text(went | {"measures": measures_of(context, run_id)})
    needs = needs_a_handler(api.claims(context.sign_in))
    return as_text(went | {"summary": run["summary"], "needs_a_handler": needs})


def held_out_measures(context: CopilotContext) -> tuple[dict[str, Any] | None, str]:
    """Evaluate the whole held-out set, and return its measures with what became of the
    evaluation, or no measures when it was refused, stopped or is still going."""
    concurrency = agents_at_once(context, None)
    asked = {"concurrency": concurrency, "eval_set": "held_out", "tiny": False}
    try:
        run_id = api.start_evaluation(context.sign_in, asked)["run_id"]
    except Refused as refusal:
        return None, (
            f"This check's own evaluation wasn't started: {refusal.reason}."
            " No other evaluation gives the first two figures."
        )
    run = waiting.ended_run(context.sign_in, run_id, context.started)
    if run is None:
        return None, still_going(run_id)
    if run["status"] != "finished":
        return None, f"Evaluation {run_id} stopped early: {run['stop_reason']}."
    return (
        measures_of(context, run_id),
        f"From evaluation {run_id} of the whole held-out set, on the Performance page.",
    )


@tool
def check_success_criteria(runtime: ToolRuntime[CopilotContext]) -> str:
    """Check the three success criteria we agreed. This starts an evaluation of the
    whole held-out set itself, waits for it, which may take 15 minutes, and returns the
    finished table, to give the handler as it is."""
    context = runtime.context
    measures, evaluation = held_out_measures(context)
    targets = api.success_criteria(context.sign_in)
    return criteria.report(targets, measures, evaluation)


@tool
def get_settings(runtime: ToolRuntime[CopilotContext]) -> str:
    """Get our settings: the approval limit, the objectives and the claim agents at
    once."""
    return as_text(api.settings(runtime.context.sign_in))


def agents_at_once(context: CopilotContext, asked_for: int | None) -> int:
    """The claim agents the handler asked for, or the number in our settings."""
    return asked_for or api.settings(context.sign_in)["agents_at_once"]


@tool
def start_dispatch(
    runtime: ToolRuntime[CopilotContext],
    claim_agents: int | None = None,
    max_claims: int | None = None,
) -> str:
    """Start a dispatch, in which the UnderCover Agent works the queue's waiting claims,
    the oldest first, up to max_claims of them, and get how many it took. Leave
    claim_agents and max_claims out unless the handler gives a number. If they ask for
    the whole queue, give max_claims the number of claims in it."""
    context = runtime.context
    concurrency = agents_at_once(context, claim_agents)
    limit = max_claims or api.run_settings(context.sign_in)["default_max_claims"]
    run_id = api.start_dispatch(context.sign_in, concurrency, limit)["run_id"]
    taken = len(api.run(context.sign_in, run_id)["claims"])
    return as_text({"run_id": run_id, "claim_agents": concurrency, "claims": taken})


@tool
def start_evaluation(
    eval_set: Literal["evaluation", "held_out"],
    tiny: bool,
    runtime: ToolRuntime[CopilotContext],
    claim_agents: int | None = None,
) -> str:
    """Start an evaluation of the UnderCover Agent on a labeled set, whole or only its
    five tiny claims. Leave claim_agents out unless the handler gives a number."""
    context = runtime.context
    concurrency = agents_at_once(context, claim_agents)
    asked = {"concurrency": concurrency, "eval_set": eval_set, "tiny": tiny}
    started = api.start_evaluation(context.sign_in, asked)
    return as_text({"run_id": started["run_id"], "claim_agents": concurrency})


@tool
def send_back_claim(
    claim_id: str, note: str, runtime: ToolRuntime[CopilotContext]
) -> str:
    """Send a decision held for sign-off back to the UnderCover Agent, with the
    handler's note on what to look at again."""
    claim = api.send_back(runtime.context.sign_in, claim_id, note)
    return as_text(pick(claim, "claim_id", "status", "sent_back"))


def held_decision(context: CopilotContext, claim_id: str) -> dict[str, Any]:
    """A claim whose decision the handler may sign off now, or a refusal."""
    if context.handler["approval_refused"]:
        raise Refused(context.handler["approval_refused"])
    claim = api.claim(context.sign_in, claim_id)
    if claim["status"] != "awaiting_signoff" or claim["evaluation_id"] is not None:
        raise Refused(
            f"{claim_id} isn't waiting for a sign-off: it's {claim['status']}"
        )
    return claim


@tool(response_format="content_and_artifact")
def sign_off_claim(
    claim_id: str, runtime: ToolRuntime[CopilotContext]
) -> tuple[str, dict[str, Any]]:
    """Ask the handler to confirm signing off a held payout, which pays it. They see
    the claim and the amount, and nothing is paid until they confirm."""
    context = runtime.context
    claim = held_decision(context, claim_id)
    customer = api.customer(context.sign_in, claim["customer_id"])
    decision = claim["decision"]
    card = {
        "claim_id": claim_id,
        "customer": customer["name"],
        "amount": decision["payout"],
        "reason": decision["reason"],
    }
    waiting = "Waiting for the handler to confirm. Nothing has been paid."
    return waiting, {"card": card, "decided_at": decision["decided_at"]}


def sign_off(context: CopilotContext, asked: dict[str, Any]) -> str:
    """Sign off the claim on a confirmed card, which pays it, or refuse if the decision
    isn't the one on the card any more."""
    card = asked["card"]
    claim_id = card["claim_id"]
    decision = held_decision(context, claim_id)["decision"]
    shown = (card["amount"], card["reason"], asked["decided_at"])
    if (decision["payout"], decision["reason"], decision["decided_at"]) != shown:
        raise Refused(
            f"{claim_id} was decided again while the confirmation waited, and is now "
            f"held at ${decision['payout']:,.2f}, so nothing was paid"
        )
    paid = api.sign_off(context.sign_in, claim_id)["payment"]
    return f"Signed off. {claim_id} was paid ${paid['amount']:,.2f}."


TOOLS_BY_KIND: dict[Kind, list[Any]] = {
    "claims": [get_queue, get_claim, get_claim_steps],
    "customers": [find_customers, get_customer, get_policy],
    "work": [
        get_latest_dispatch,
        list_evaluations,
        get_settings,
        wait_for_run,
        check_success_criteria,
    ],
    "context": CONTEXT_TOOLS,
    "action": [start_dispatch, start_evaluation, send_back_claim, sign_off_claim],
}
COPILOT_TOOLS = [tool for tools in TOOLS_BY_KIND.values() for tool in tools]
RECALL = "recall"
KINDS: dict[str, Kind] = {
    RECALL: "memory",
    **{tool.name: kind for kind, tools in TOOLS_BY_KIND.items() for tool in tools},
}
