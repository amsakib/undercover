"""UnderCover's context layer: data governance's definitions, plans, rules,
reference data and documents as a read-only MCP server.

`build_server()` makes the server; `uv run -m context` serves it on the laptop,
and `handler` on AWS Lambda behind a Function URL, a fresh server for each
request since a server's session manager runs only once.
"""

from typing import Any, Literal

from mangum import Mangum
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from context.files import (
    CLAIM_RULES,
    DATA_DICTIONARY,
    DOCUMENTS,
    GLOSSARY,
    PLANS,
    REFERENCE_DATA,
    DataFile,
    Document,
)

EXCERPT = 200
READ_ONLY = ToolAnnotations(readOnlyHint=True)

DocumentName = Literal["policy_wording", "claims_manual"]


def where(found_in: DataFile | Document) -> dict[str, Any]:
    """The file an answer comes from, with its system, owner and review date."""
    return {"file": found_in.file, "source": found_in.source}


def words_in(query: str, *texts: str) -> bool:
    """Whether every word of a query is in the texts, ignoring case."""
    words = query.lower().split()
    joined = " ".join(texts).lower()
    return bool(words) and all(w in joined for w in words)


def excerpt(query: str, text: str) -> str:
    """The part of a text around the query's first word."""
    start = max(text.lower().find(query.lower().split()[0]) - EXCERPT // 2, 0)
    return text[start : start + EXCERPT]


def lookup_term(term: str) -> dict[str, Any]:
    """Look up a term the policy wording defines, with the sections it comes from."""
    terms = GLOSSARY.data["terms"]
    for entry in terms:
        if entry["term"].lower() == term.strip().lower():
            return where(GLOSSARY) | entry
    return where(GLOSSARY) | {
        "unknown_term": term,
        "terms": [entry["term"] for entry in terms],
    }


def describe_fields(
    record: Literal["claim", "policy", "previous_claim"],
) -> dict[str, Any]:
    """Describe what each field means in a claim, a policy or an earlier claim."""
    found = next(r for r in DATA_DICTIONARY.data["records"] if r["record"] == record)
    return where(DATA_DICTIONARY) | found


def get_plan(plan: Literal["economy", "premium", "first"]) -> dict[str, Any]:
    """Get a plan's limits, the benefits its deductible applies to and the add-ons."""
    found = next(p for p in PLANS.data["plans"] if p["plan"] == plan)
    return (
        where(PLANS)
        | found
        | {
            "deductible_applies_to": PLANS.data["deductible_applies_to"],
            "add_ons": PLANS.data["add_ons"],
        }
    )


def get_claim_rules() -> dict[str, Any]:
    """Get the rules applied to every claim, with their numbers and sections."""
    return where(CLAIM_RULES) | {"rules": CLAIM_RULES.data["rules"]}


def search_reference_data(query: str) -> dict[str, Any]:
    """Find the facts about events, places and products that hold every word."""
    found = [
        {"topic": topic["topic"], "fact": fact}
        for topic in REFERENCE_DATA.data["topics"]
        for fact in topic["facts"]
        if words_in(query, fact)
    ]
    return where(REFERENCE_DATA) | {"query": query, "facts": found}


def search_documents(query: str) -> dict[str, Any]:
    """Find the sections of the wording and the manual that hold every word."""
    found = [
        where(document)
        | {
            "document": section.document,
            "number": section.number,
            "title": section.title,
            "excerpt": excerpt(query, section.text),
        }
        for document in DOCUMENTS.values()
        for section in document.sections.values()
        if words_in(query, section.title, section.text)
    ]
    return {"query": query, "sections": found}


def read_section(document: DocumentName, number: int) -> dict[str, Any]:
    """Read one numbered section of the policy wording or the claims manual."""
    found = DOCUMENTS[document]
    if number not in found.sections:
        raise ToolError(f"No section {number} in {document}")
    section = found.sections[number]
    return (
        where(found)
        | {"version": found.version, "document": document, "number": number}
        | {"title": section.title, "text": section.text}
    )


TOOLS = (
    lookup_term,
    describe_fields,
    get_plan,
    get_claim_rules,
    search_reference_data,
    search_documents,
    read_section,
)


def build_server() -> FastMCP:
    """The context layer's MCP server, stateless and answering in JSON."""
    server = FastMCP(
        "undercover-context",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )
    for tool in TOOLS:
        server.add_tool(tool, annotations=READ_ONLY)
    return server


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Answer one Function URL request on AWS Lambda."""
    return Mangum(build_server().streamable_http_app(), lifespan="auto")(event, context)
