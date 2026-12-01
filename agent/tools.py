"""The claim agent's tools.

Each tool gets its claim from the agent's context, so it acts only on the claim
the agent was given.
"""

import json
from dataclasses import dataclass
from typing import Any, Literal

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent import api

DOCUMENT_NAMES = {"wording": "Policy wording", "manual": "Claims manual"}


@dataclass
class ClaimContext:
    """The one claim a claim agent works, and the run it works in, if any."""

    claim_id: str
    run_id: int | None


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
def get_claim(runtime: ToolRuntime[ClaimContext]) -> dict[str, Any]:
    """Get the claim you are deciding: the story, the items and the documents."""
    return api.claim(runtime.context.claim_id)


@tool
def get_policy(policy_id: str) -> dict[str, Any]:
    """Get the customer's policy: the plan, add-ons, trip dates and travelers."""
    return api.policy(policy_id)


@tool
def get_claim_history(customer_id: str) -> list[dict[str, Any]]:
    """Get the customer's earlier claims."""
    return api.claim_history(customer_id)


@tool
def get_plan(plan: str) -> dict[str, Any]:
    """Get a plan's limits, the add-ons and where the deductible applies."""
    return api.plan(plan)


@tool
def get_contents(document: api.Document) -> dict[str, Any]:
    """List the sections of the policy wording or the claims manual."""
    return api.contents(document)


@tool
def get_section(
    document: api.Document, section: str, runtime: ToolRuntime[ClaimContext]
) -> dict[str, str]:
    """Read one numbered section of the policy wording or the claims manual."""
    found = api.section(document, section)
    read = f"{DOCUMENT_NAMES[document]} {found['section']}. {found['title']}"
    api.record_step(runtime.context.claim_id, "read", read)
    return found


@tool
def search_documents(query: str) -> list[dict[str, str]]:
    """Find the sections of the wording and the manual that mention every word."""
    return api.search(query)


@tool(parse_docstring=True)
def work_out_payout(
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
    return api.work_out_payout(
        runtime.context.claim_id,
        {
            "benefit": benefit,
            "lines": [line.model_dump() for line in lines],
            "paid_by_others": paid_by_others,
        },
    )


@tool
def record_decision(
    decision: Literal["approve", "decline", "refer"],
    payout: float,
    reasons: str,
    policy_section: str,
    runtime: ToolRuntime[ClaimContext],
) -> Command[Any]:
    """Record the decision, the payout in US dollars, the reasons and the section."""
    claim = api.record_decision(
        runtime.context.claim_id,
        {
            "decision": decision,
            "payout": payout,
            "reasons": reasons,
            "policy_section": policy_section,
        },
    )
    recorded = {"status": claim["status"], "decision": claim["decision"]}
    message = ToolMessage(
        json.dumps(recorded),
        name="record_decision",
        tool_call_id=runtime.tool_call_id or "",
    )
    return Command(update={**recorded, "messages": [message]})


CLAIM_TOOLS = [
    get_claim,
    get_policy,
    get_claim_history,
    get_plan,
    get_contents,
    get_section,
    search_documents,
    work_out_payout,
    record_decision,
]
