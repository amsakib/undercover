"""Working out the payout on a claim with UnderCover's payout rules, keeping the
latest calculation for each attempt at the claim."""

from fastapi import APIRouter
from sqlalchemy import Connection, delete, insert

from backend.auth import AgentKey
from backend.business_settings import approval_limit
from backend.claim_records import claim_row
from backend.db import DB, fetch, setting
from backend.payout import Payout, Rules, work_out_payout
from backend.schemas import PayoutRequest
from backend.tables import calculations, claims, plans, policies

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
    found = work_out_payout(
        policy, rules, request.benefit, request.lines, request.paid_by_others
    )
    keep(conn, claim_id, found)
    return found


def keep(conn: Connection, claim_id: str, found: Payout) -> None:
    """Keep a calculation as the latest for the claim's current attempt."""
    attempt = claim_row(conn, claim_id).attempts
    conn.execute(
        delete(calculations).where(
            calculations.c.claim_id == claim_id, calculations.c.attempt == attempt
        )
    )
    conn.execute(
        insert(calculations).values(
            claim_id=claim_id,
            attempt=attempt,
            calculation=found["calculation"],
            payout=found["payout"],
        )
    )
    conn.commit()
