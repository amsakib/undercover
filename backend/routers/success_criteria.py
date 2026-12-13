"""The success criteria we agreed for the pilot."""

from typing import Any

from fastapi import APIRouter

from backend.auth import Handler
from backend.db import DB
from backend.success_criteria import criteria

router = APIRouter(prefix="/api/success-criteria", dependencies=[Handler])


@router.get("", operation_id="get_success_criteria")
def get_success_criteria(conn: DB) -> dict[str, Any]:
    """Get the success criteria's targets, and the payouts over the approval limit
    with how many a handler signed off."""
    return criteria(conn)
