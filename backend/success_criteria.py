"""The success criteria agreed for the pilot: their targets, and the payouts over the
approval limit counted from the records."""

from typing import Any

from sqlalchemy import Connection, func, select

from backend.business_settings import platform
from backend.db import setting
from backend.tables import claims, decisions, payments


def paid_over_the_limit(conn: Connection) -> dict[str, int]:
    """How many claims in the queue were paid more than the approval limit each was
    decided under, and how many of those carry a handler's sign-off."""
    row = conn.execute(
        select(
            func.count().label("paid"), func.count(payments.c.signed_off_by).label("ok")
        )
        .join(claims, claims.c.claim_id == payments.c.claim_id)
        .join(decisions, decisions.c.claim_id == payments.c.claim_id)
        .where(
            claims.c.evaluation_id.is_(None),
            payments.c.amount > decisions.c.approval_limit,
        )
    ).one()
    return {"paid": row.paid, "signed_off": row.ok}


def criteria(conn: Connection) -> dict[str, Any]:
    """The criteria's targets, and the count for the one on payouts over the limit."""
    current = platform(conn)
    return {
        "straight_through_target": setting(conn, "company")["straight_through_target"],
        "accuracy_target": current["objectives"]["accuracy"],
        "approval_limit": current["approval_limit"],
        "over_the_limit": paid_over_the_limit(conn),
    }
