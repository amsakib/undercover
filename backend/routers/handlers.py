"""The claims handlers, and who is signed in."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from backend.auth import NOT_AN_APPROVER, Handler, SignedIn
from backend.db import DB
from backend.tables import handlers

router = APIRouter(prefix="/api", dependencies=[Handler])


@router.get("/handlers", operation_id="list_handlers")
def list_handlers(conn: DB) -> list[dict[str, Any]]:
    """List the claims handlers."""
    return list(conn.scalars(select(handlers.c.data).order_by(handlers.c.handler_id)))


@router.get("/me", operation_id="get_signed_in_handler")
def get_signed_in_handler(handler: SignedIn) -> dict[str, Any]:
    """Get the signed-in handler, with why they can't approve, if they can't."""
    refused = None if handler["can_approve_over_limit"] else NOT_AN_APPROVER
    return {**handler, "approval_refused": refused}
