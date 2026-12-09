"""What the claim agent remembers of each customer, in AgentCore Memory.

For each claim it decides, two events go under the customer and the claim: the
claim as the customer's message and the decision as the agent's. The story and
the documents stay on the claim, since a story is where a customer's text could
try to instruct us and the documents hold whole medical records. A search looks
only under the claim's customer, and leaves out the claim being worked.
"""

from pathlib import PurePosixPath
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.store.base import BaseStore

SEARCH_LIMIT = 5
UNREACHABLE = (BotoCoreError, ClientError)


def told(claim: dict[str, Any]) -> str:
    """The claim as we remember the customer telling it."""
    items = "; ".join(
        f"{item['description']} (${item['amount']:,.2f})" for item in claim["items"]
    )
    return (
        f"Claim {claim['claim_id']} under {claim['claim_type']}, for an incident "
        f"on {claim['incident_date']} in {claim['incident_location']}: "
        f"{claim['summary']}. Items claimed: {items}."
    )


def decided(claim_id: str, decision: dict[str, Any]) -> str:
    """The decision as we remember making it."""
    return (
        f"Decision on {claim_id}: {decision['decision']}, a payout of "
        f"${decision['payout']:,.2f}, relying on {decision['section']}. "
        f"{decision['reason']}"
    )


def save(store: BaseStore, claim: dict[str, Any], decision: dict[str, Any]) -> str:
    """Save a decided claim's two events under its customer and itself, and
    return what was saved."""
    namespace = (claim["customer_id"], claim["claim_id"])
    events = [
        HumanMessage(told(claim)),
        AIMessage(decided(claim["claim_id"], decision)),
    ]
    for key, message in zip(("claim", "decision"), events, strict=True):
        store.put(namespace, key, {"message": message})
    return "\n".join(str(message.content) for message in events)


def of_claim(namespace: str, customer_id: str, claim_id: str) -> bool:
    """Whether a memory's namespace is where one claim of a customer's is
    summarized, /customers/<customer>/claims/<claim>/."""
    parts = PurePosixPath(namespace).parts[-4:]
    return parts == ("customers", customer_id, "claims", claim_id)


def search(store: BaseStore, customer_id: str, claim_id: str, query: str) -> list[str]:
    """What we remember about a customer that matches the query, leaving out the
    summary of the claim being worked."""
    found = store.search(("customers", customer_id), query=query, limit=SEARCH_LIMIT)
    return [
        item.value["content"]
        for item in found
        if not any(
            of_claim(n, customer_id, claim_id) for n in item.value.get("namespaces", [])
        )
    ]
