"""What needs a handler, worked out from the claims' records and never by the model."""

from typing import Any


def needs_a_handler(claims: list[dict[str, Any]]) -> dict[str, Any]:
    """The queue's claims that need a handler: the payouts held for a sign-off with
    their amounts, the claims referred or left for a handler, and the claims sent back
    that the agent hasn't worked yet."""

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
        "sent_back_not_worked_yet": [
            named(c) for c in claims if c["status"] == "sent_back"
        ],
    }
