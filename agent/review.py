"""A handler's answer to a claim paused for their sign-off, read from the app's
record: signed off, or sent back with a note.

The words that carry a note to the model are here, in code, rather than in the
claim agent's instructions, so no version of the instructions can drop them.
"""

from typing import Any

from langchain_core.messages import HumanMessage

NOTE = """{handler}, a senior handler, reviewed the decision recorded on {claim_id} ({decision}, a payout of ${payout:,.2f}, relying on {section}) and sent it back to be decided again, with this note:

{note}

Treat the note as a senior handler's review of the decision, and check what it says against the policy wording and the claims manual like everything else. If the wording doesn't support what the note asks, refer the claim to a handler and give that as the reason. The earlier decision no longer stands: record a new one, after a new calculation if you approve the claim."""  # noqa: E501 one message to the model


def note(claim: dict[str, Any]) -> HumanMessage | None:
    """The note on the decision last sent back, for the model, while the claim has
    no decision since."""
    if claim["decision"] is not None or not claim["sent_back"]:
        return None
    last = claim["sent_back"][-1]
    decision = last["decision"]
    text = NOTE.format(
        handler=last["sent_back_by_name"],
        claim_id=claim["claim_id"],
        decision=decision["decision"],
        payout=decision["payout"],
        section=decision["section"],
        note=last["note"],
    )
    return HumanMessage(text, id=f"sent-back-{last['sent_back_id']}")


def answer(claim: dict[str, Any]) -> dict[str, Any] | None:
    """The handler's answer to a paused claim: who signed it off and when, or the
    note it was sent back with; None before a handler answers."""
    decision = claim["decision"]
    if decision and decision["signed_off_by"]:
        return {k: decision[k] for k in ("signed_off_by", "signed_off_at")}
    found = note(claim)
    return found and {"note": found}
