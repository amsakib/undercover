"""What needs a handler, worked out from the claims' records and never by the model."""

from typing import Any


def needs_a_handler(claims: list[dict[str, Any]]) -> dict[str, Any]:
    """The queue's claims that need a handler: the payouts held for a sign-off with
    their amounts, the claims referred or left for a handler, the claims a handler
    stopped, and the claims sent back that the agent hasn't worked yet."""

    def named(claim: dict[str, Any]) -> dict[str, Any]:
        return {k: claim[k] for k in ("claim_id", "customer_name", "summary")}

    return {
        "held_for_sign_off": [
            named(c) | {"payout": c["decision"]["payout"]}
            for c in claims
            if c["status"] == "awaiting_signoff"
        ],
        "referred": [
            named(c)
            for c in claims
            if c["decision"] and c["decision"]["decision"] == "refer"
        ],
        "left_for_a_handler": [
            named(c) for c in claims if c["status"] == "needs_handler"
        ],
        "stopped_until_resumed": [named(c) for c in claims if c["status"] == "stopped"],
        "sent_back_not_worked_yet": [
            named(c) for c in claims if c["status"] == "sent_back"
        ],
    }


def where_things_stand(claims: list[dict[str, Any]]) -> str:
    """What needs a handler now, as a list for the model: ids and amounts only, since
    a claim's summary comes from its customer."""
    needs = needs_a_handler(claims)

    def ids(need: str) -> str:
        return ", ".join(c["claim_id"] for c in needs[need]) or "none"

    held = [f"{c['claim_id']} ${c['payout']:,.2f}" for c in needs["held_for_sign_off"]]
    return "\n".join(
        [
            f"- Held for a sign-off, and not paid: {'; '.join(held) or 'none'}",
            f"- Referred by the agent: {ids('referred')}",
            f"- Left for a handler: {ids('left_for_a_handler')}",
            f"- Stopped by a handler until resumed: {ids('stopped_until_resumed')}",
            f"- Sent back and not worked yet: {ids('sent_back_not_worked_yet')}",
        ]
    )
