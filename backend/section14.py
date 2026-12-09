"""Claims manual section 14: what every decision record holds. Each check
returns what a decision is missing, or None when it has everything."""

from typing import Any

from backend.schemas import Decision

SECTION = "Claims manual section 14"


def refusal(missing: str) -> str:
    """Why a decision was refused, naming the section."""
    return f"{SECTION}: the decision record needs {missing}"


def missing_from(decision: Decision) -> str | None:
    """What the decision itself is missing."""
    payout = round(decision.payout, 2)
    if not decision.reason.strip():
        return "a reason in plain language"
    if not decision.section.strip():
        return "the section relied on"
    if not decision.decided_by.strip():
        return "who or what made the decision"
    if decision.decision == "approve" and payout == 0:
        return "a payout over 0 for an approval; decline or refer a claim that pays 0"
    if decision.decision != "approve" and payout != 0:
        return "a payout of 0 for a decline or a referral"
    return None


def missing_calculation(
    decision: Decision, calculation: dict[str, Any] | None
) -> str | None:
    """What an approval is missing from the calculation on file for this attempt."""
    if calculation is None:
        return "the calculation for this attempt; work out the payout first"
    if round(decision.payout, 2) != calculation["payout"]:
        return f"the payout the calculation gave, {calculation['payout']:.2f}"
    return None
