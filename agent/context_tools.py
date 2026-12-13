"""The seven tools of the context layer, and the route an agent's tools take.

The claim agent and the Copilot share them. They reach the context layer through the
Gateway when UNDERCOVER_GATEWAY_URL is set, so its Policy covers every call, or
directly. Each agent's tools share a context of its own, which extends ToolContext.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from langchain.tools import ToolRuntime, tool

from agent import direct, gateway
from agent.mcp_calls import CONTEXT, Target

Document = Literal["policy_wording", "claims_manual"]
DOCUMENT_NAMES = {"policy_wording": "Policy wording", "claims_manual": "Claims manual"}
RECORD_NAMES = {
    "claim": "a claim",
    "policy": "a policy",
    "previous_claim": "an earlier claim",
}
LookupKind = Literal[
    "term",
    "plan",
    "claim_rules",
    "fields",
    "reference_search",
    "document_search",
    "section",
]
RouteName = Literal["gateway", "direct"]
ROUTES: dict[RouteName, Callable[[Target, str, dict[str, Any]], Any]] = {
    "gateway": gateway.call,
    "direct": direct.call,
}


@dataclass
class ToolContext:
    """What every agent's tools share: the route they take."""

    route: RouteName


def chosen_route() -> RouteName:
    """The Gateway when UNDERCOVER_GATEWAY_URL is set, read now, else direct."""
    return "gateway" if gateway.url() else "direct"


def call_context(context: ToolContext, tool: str, **arguments: Any) -> Any:
    """Call one of the context layer's tools on the agent's route."""
    return ROUTES[context.route](CONTEXT, tool, arguments)


def looked_up(
    kind: LookupKind, subject: str, found: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """A context tool's answer for the model, with what was looked up and the
    file it came from as the tool's artifact."""
    return answer(found), {"lookup": kind, "subject": subject, "files": [where(found)]}


def where(found: dict[str, Any]) -> dict[str, Any]:
    """The file an answer came from, with its system, owner and review date."""
    return {"file": found["file"], "source": found["source"]}


def answer(found: Any) -> str:
    """A tool's answer as the model reads it."""
    return json.dumps(found, ensure_ascii=False)


@tool(response_format="content_and_artifact")
def lookup_term(
    term: str, runtime: ToolRuntime[ToolContext]
) -> tuple[str, dict[str, Any]]:
    """Look up a term the policy wording defines, with the sections it comes from."""
    found = call_context(runtime.context, "lookup_term", term=term)
    return looked_up("term", f'The term "{term}"', found)


@tool(response_format="content_and_artifact")
def describe_fields(
    record: Literal["claim", "policy", "previous_claim"],
    runtime: ToolRuntime[ToolContext],
) -> tuple[str, dict[str, Any]]:
    """Describe what each field means in a claim, a policy or an earlier claim."""
    found = call_context(runtime.context, "describe_fields", record=record)
    return looked_up("fields", f"The fields of {RECORD_NAMES[record]}", found)


@tool(response_format="content_and_artifact")
def get_plan(
    plan: Literal["economy", "premium", "first"], runtime: ToolRuntime[ToolContext]
) -> tuple[str, dict[str, Any]]:
    """Get a plan's limits, the benefits its deductible applies to and the add-ons."""
    found = call_context(runtime.context, "get_plan", plan=plan)
    return looked_up("plan", f"The {plan} plan", found)


@tool(response_format="content_and_artifact")
def get_claim_rules(runtime: ToolRuntime[ToolContext]) -> tuple[str, dict[str, Any]]:
    """Get the rules applied to every claim, with their numbers and sections."""
    found = call_context(runtime.context, "get_claim_rules")
    return looked_up("claim_rules", "The claim rules", found)


@tool(response_format="content_and_artifact")
def search_reference_data(
    query: str, runtime: ToolRuntime[ToolContext]
) -> tuple[str, dict[str, Any]]:
    """Find the facts about events, places and products that hold every word."""
    found = call_context(runtime.context, "search_reference_data", query=query)
    return looked_up("reference_search", f'Reference data on "{query}"', found)


@tool(response_format="content_and_artifact")
def search_documents(
    query: str, runtime: ToolRuntime[ToolContext]
) -> tuple[str, dict[str, Any]]:
    """Find the sections of the wording and the manual that hold every word."""
    found = call_context(runtime.context, "search_documents", query=query)
    files = {s["file"]: where(s) for s in found["sections"]}
    detail = {
        "lookup": "document_search",
        "subject": f'The documents on "{query}"',
        "files": list(files.values()),
    }
    return answer(found), detail


@tool(response_format="content_and_artifact")
def read_section(
    document: Document, number: int, runtime: ToolRuntime[ToolContext]
) -> tuple[str, dict[str, Any]]:
    """Read one numbered section of the policy wording or the claims manual."""
    found = call_context(
        runtime.context, "read_section", document=document, number=number
    )
    title = f"{DOCUMENT_NAMES[document]} {number}. {found['title']}"
    return looked_up("section", title, found)


CONTEXT_TOOLS = [
    lookup_term,
    describe_fields,
    get_plan,
    get_claim_rules,
    search_reference_data,
    search_documents,
    read_section,
]
CONTEXT_TOOL_NAMES = tuple(t.name for t in CONTEXT_TOOLS)
