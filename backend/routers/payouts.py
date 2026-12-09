"""Working out the payout on a claim with UnderCover's payout rules."""

from fastapi import APIRouter

from backend.auth import AgentKey
from backend.business_settings import approval_limit
from backend.db import DB, fetch, setting
from backend.payout import Payout, Rules, work_out_payout
from backend.schemas import PayoutRequest
from backend.tables import claims, plans, policies

router = APIRouter(prefix="/api/claims", dependencies=[AgentKey])


@router.post("/{claim_id}/payout", operation_id="calculate_payout")
def payout(claim_id: str, request: PayoutRequest, conn: DB) -> Payout:
    """Work out the payout on an approved claim with UnderCover's payout rules."""
    claim = fetch(conn, claims, claim_id)
    policy = fetch(conn, policies, claim["policy_id"])
    add_ons = {a["add_on"]: a for a in setting(conn, "add_ons")}
    company = setting(conn, "company")
    rules = Rules(
        plan=fetch(conn, plans, policy["plan"]),
        electronics_plus_limit=add_ons["electronics_plus"][
            "electronics_per_item_limit"
        ],
        deductible_applies_to=setting(conn, "deductible_applies_to"),
        meals_per_traveler_per_day=company["meal_allowance_without_receipts"]["amount"],
        approval_limit=approval_limit(conn),
    )
    return work_out_payout(
        policy, rules, request.benefit, request.lines, request.paid_by_others
    )
