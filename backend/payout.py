"""UnderCover's payout rules for an approved claim.

The rules come from section 10 of the policy wording, the plan limits in the
context layer's context/plans.yaml, the settings in data/company.json and sections
6, 7 and 10 of the claims manual.
"""

from dataclasses import dataclass
from math import ceil, inf
from typing import Any, TypedDict

from backend.schemas import Benefit, Line

CASH_LIMIT = 100.0
HOTEL_NIGHT_LIMIT = 350.0

BENEFIT_MAXIMUM = {
    "trip_cancellation": "trip_cancellation_max",
    "trip_interruption": "trip_cancellation_max",
    "trip_delay": "trip_delay_max",
    "baggage_delay": "baggage_delay_max",
    "baggage": "baggage_max",
    "passport": "passport_max",
    "emergency_medical": "emergency_medical_max",
}


@dataclass
class Rules:
    """The limits that apply to one policy's claims."""

    plan: dict[str, Any]
    electronics_plus_limit: float
    deductible_applies_to: list[str]
    meals_per_traveler_per_day: float
    approval_limit: float


class Step(TypedDict):
    """One line of the calculation."""

    step: str
    amount: float


class Payout(TypedDict):
    """The payout on a claim and the calculation behind it."""

    calculation: list[Step]
    payout: float
    needs_sign_off: bool


def step(description: str, amount: float) -> Step:
    """Make one line of the calculation, rounded to the cent."""
    return {"step": description, "amount": round(amount, 2)}


def limit_for(line: Line, policy: dict[str, Any], rules: Rules) -> float:
    """Return the most UnderCover pays for one line, or infinity for no limit."""
    travelers = len(policy["travelers"])
    match line.kind:
        case "item":
            return rules.plan["per_item_limit"] * line.quantity
        case "electronics":
            per_item = (
                rules.electronics_plus_limit
                if "electronics_plus" in policy["add_ons"]
                else rules.plan["per_item_limit"]
            )
            return per_item * line.quantity
        case "hotel":
            return HOTEL_NIGHT_LIMIT * ceil(travelers / 2) * line.nights
        case "meals_without_receipts":
            days = ceil(line.hours / 24)
            return rules.meals_per_traveler_per_day * travelers * days
        case _:
            return inf


def eligible_amount(line: Line, policy: dict[str, Any], rules: Rules) -> Step:
    """Return the amount claimed on one line, or its limit if that is lower."""
    limit = limit_for(line, policy, rules)
    if line.amount > limit:
        return step(f"{line.description}, limited to ${limit:,.2f}", limit)
    return step(line.description, line.amount)


def benefit_maximum(policy: dict[str, Any], benefit: Benefit, rules: Rules) -> float:
    """Return the plan's maximum for a benefit, capped at the trip cost for a trip."""
    maximum = rules.plan[BENEFIT_MAXIMUM[benefit]]
    if benefit in ("trip_cancellation", "trip_interruption"):
        return min(maximum, policy["trip"]["trip_cost"])
    return maximum


def work_out_payout(
    policy: dict[str, Any],
    rules: Rules,
    benefit: Benefit,
    lines: list[Line],
    paid_by_others: float,
) -> Payout:
    """Work out the payout on an approved claim, following section 10 of the wording."""
    calculation = [
        eligible_amount(line, policy, rules) for line in lines if line.kind != "cash"
    ]
    cash = sum(line.amount for line in lines if line.kind == "cash")
    if cash:
        calculation.append(
            step(f"Cash, up to ${CASH_LIMIT:,.0f} in all", min(cash, CASH_LIMIT))
        )
    total = sum(entry["amount"] for entry in calculation)

    if paid_by_others:
        calculation.append(
            step("Less what others have paid or refunded", -paid_by_others)
        )
        total -= paid_by_others

    if benefit in rules.deductible_applies_to and total > 0:
        deductible = min(rules.plan["deductible"], total)
        if deductible:
            calculation.append(step("Less the deductible", -deductible))
            total -= deductible

    maximum = benefit_maximum(policy, benefit, rules)
    if total > maximum:
        calculation.append(
            step(
                f"Less the amount over the maximum of ${maximum:,.0f}", maximum - total
            )
        )
        total = maximum

    if total < 0:
        calculation.append(step("Nothing is left to pay", -total))
        total = 0.0

    payout = round(total, 2)
    return {
        "calculation": calculation,
        "payout": payout,
        "needs_sign_off": payout > rules.approval_limit,
    }
