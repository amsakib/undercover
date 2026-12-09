"""The claim agent's tools, and the state they share.

Each tool gets its claim, policy and customer from the agent's context, so it
acts only on the claim the agent was given. The tools reach the app and the
context layer on the claim's route: through the Gateway when
UNDERCOVER_GATEWAY_URL is set, so its Policy covers every call, or directly.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent import api, direct, gateway, memory
from agent.mcp_calls import APP, CONTEXT, Target

AGENT_NAME = "UnderCover Agent"

Document = Literal["policy_wording", "claims_manual"]
DOCUMENT_NAMES = {"policy_wording": "Policy wording", "claims_manual": "Claims manual"}

RouteName = Literal["gateway", "direct"]
ROUTES: dict[RouteName, Callable[[Target, str, dict[str, Any]], Any]] = {
    "gateway": gateway.call,
    "direct": direct.call,
}


@dataclass
class ClaimContext:
    """The one claim a claim agent works, with its policy and customer; the run
    it works in, if any; the configuration's version; the route its tools take;
    and whether it is an evaluation's copy."""

    claim_id: str
    run_id: int | None
    policy_id: str
    customer_id: str
    version: int
    route: RouteName
    evaluation: bool


def chosen_route() -> RouteName:
    """The Gateway when UNDERCOVER_GATEWAY_URL is set, read now, else direct."""
    return "gateway" if gateway.url() else "direct"


def claim_context(
    claim: dict[str, Any], run_id: int | None, version: int, route: RouteName
) -> ClaimContext:
    """The context for a claim agent working one claim."""
    return ClaimContext(
        claim_id=claim["claim_id"],
        run_id=run_id,
        policy_id=claim["policy_id"],
        customer_id=claim["customer_id"],
        version=version,
        route=route,
        evaluation=claim["evaluation_id"] is not None,
    )


def call_app(context: ClaimContext, operation: str, **arguments: Any) -> Any:
    """Call one of the app's operations on the claim's route."""
    return ROUTES[context.route](APP, operation, arguments)


def call_context(context: ClaimContext, tool: str, **arguments: Any) -> Any:
    """Call one of the context layer's tools on the claim's route."""
    return ROUTES[context.route](CONTEXT, tool, arguments)


def claim_text(claim: dict[str, Any]) -> str:
    """A claim as the claim agent and the check read it."""
    return json.dumps(claim, indent=2)


def pay(context: ClaimContext, amount: float) -> dict[str, Any]:
    """Pay the claim its approved payout, on the claim's route."""
    return call_app(context, "pay_claim", claim_id=context.claim_id, amount=amount)


Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]


class Line(BaseModel):
    """One covered item or expense on a claim."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description="The total claimed for the line in US dollars, before any "
        "limits. For several items, the total for all of them"
    )
    quantity: int = Field(
        description="How many separate items the line holds, such as 3 for three "
        "shirts. A pair or a set is one item. 1 for anything else"
    )
    kind: Literal[
        "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
    ] = Field(
        description="item: a belonging, or a pair or set that counts as one item. "
        "electronics: only a phone, tablet, laptop, camera or its lens, e-reader or "
        "smartwatch; any other device is an item. "
        "cash: cash that was lost or stolen. "
        "expense: any other cost with a receipt, such as a medical bill, a meal, a "
        "taxi, a fee or a prepaid trip cost. "
        "hotel: a hotel during a trip delay. "
        "meals_without_receipts: meals during a trip delay with no receipts."
    )
    nights: int = Field(description="For a hotel, the number of nights; otherwise 0")
    hours: float = Field(
        description="For meals without receipts, the length of the delay in hours; "
        "otherwise 0"
    )


@tool
def get_claim(runtime: ToolRuntime[ClaimContext]) -> str:
    """Get the claim you are deciding: the story, the items and the documents."""
    context = runtime.context
    return claim_text(call_app(context, "get_claim", claim_id=context.claim_id))


@tool
def get_policy(runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Get the customer's policy: the plan, add-ons, trip dates and travelers."""
    context = runtime.context
    return call_app(context, "get_policy", policy_id=context.policy_id)


@tool
def get_claim_history(runtime: ToolRuntime[ClaimContext]) -> list[dict[str, Any]]:
    """Get the customer's earlier claims."""
    context = runtime.context
    return call_app(context, "get_claim_history", customer_id=context.customer_id)


@tool
def lookup_term(term: str, runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Look up a term the policy wording defines, with the sections it comes from."""
    return call_context(runtime.context, "lookup_term", term=term)


@tool
def describe_fields(
    record: Literal["claim", "policy", "previous_claim"],
    runtime: ToolRuntime[ClaimContext],
) -> dict[str, Any]:
    """Describe what each field means in a claim, a policy or an earlier claim."""
    return call_context(runtime.context, "describe_fields", record=record)


@tool
def get_plan(
    plan: Literal["economy", "premium", "first"], runtime: ToolRuntime[ClaimContext]
) -> dict[str, Any]:
    """Get a plan's limits, the benefits its deductible applies to and the add-ons."""
    return call_context(runtime.context, "get_plan", plan=plan)


@tool
def get_claim_rules(runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Get the rules applied to every claim, with their numbers and sections."""
    return call_context(runtime.context, "get_claim_rules")


@tool
def search_reference_data(
    query: str, runtime: ToolRuntime[ClaimContext]
) -> dict[str, Any]:
    """Find the facts about events, places and products that hold every word."""
    return call_context(runtime.context, "search_reference_data", query=query)


@tool
def search_documents(query: str, runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Find the sections of the wording and the manual that hold every word."""
    return call_context(runtime.context, "search_documents", query=query)


@tool
def read_section(
    document: Document, number: int, runtime: ToolRuntime[ClaimContext]
) -> dict[str, Any]:
    """Read one numbered section of the policy wording or the claims manual."""
    context = runtime.context
    found = call_context(context, "read_section", document=document, number=number)
    read = f"{DOCUMENT_NAMES[document]} {number}. {found['title']}"
    api.record_step(context.claim_id, "read", read)
    return found


@tool(parse_docstring=True)
def calculate_payout(
    benefit: Benefit,
    lines: list[Line],
    paid_by_others: float,
    runtime: ToolRuntime[ClaimContext],
) -> dict[str, Any]:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim,
            with any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or
            refunded for the same loss, or 0

    Returns:
        The calculation, the payout and whether it needs a handler's sign-off
    """
    return call_app(
        runtime.context,
        "calculate_payout",
        claim_id=runtime.context.claim_id,
        benefit=benefit,
        lines=[line.model_dump() for line in lines],
        paid_by_others=paid_by_others,
    )


@tool
def record_decision(
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    section: str,
    reason: str,
    runtime: ToolRuntime[ClaimContext],
) -> Command[Any]:
    """Record the decision, the payout in US dollars, the section relied on and the
    reason in plain language."""
    claim = call_app(
        runtime.context,
        "record_decision",
        claim_id=runtime.context.claim_id,
        decision=decision,
        payout=payout,
        section=section,
        reason=reason,
        decided_by=f"{AGENT_NAME}, version {runtime.context.version}",
    )
    recorded = {"status": claim["status"], "decision": claim["decision"]}
    message = ToolMessage(
        json.dumps(recorded),
        name="record_decision",
        tool_call_id=runtime.tool_call_id or "",
    )
    return Command(update={**recorded, "messages": [message]})


@tool
def search_memory(query: str, runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Search what we remember about this claim's customer from their earlier claims."""
    context = runtime.context
    if runtime.store is None:
        raise api.Refused("Memory is off for this claim")
    try:
        found = memory.search(
            runtime.store, context.customer_id, context.claim_id, query
        )
    except memory.UNREACHABLE as error:
        raise api.Refused(f"Memory couldn't be searched: {error}") from error
    return {"query": query, "memories": found}


CLAIM_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    lookup_term,
    describe_fields,
    get_plan,
    get_claim_rules,
    search_reference_data,
    search_documents,
    read_section,
    calculate_payout,
    record_decision,
]
