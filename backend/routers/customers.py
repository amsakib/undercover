"""Our customers: finding one by name, and one in full."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from backend.auth import Handler
from backend.claim_records import queue
from backend.db import DB, fetch
from backend.tables import customers, policies

router = APIRouter(prefix="/api/customers", dependencies=[Handler])


@router.get("", operation_id="find_customers")
def find_customers(name: str, conn: DB) -> list[dict[str, Any]]:
    """Find customers by any part of their name, in any case."""
    found = customers.c.data["name"].as_string()
    rows = conn.scalars(
        select(customers.c.data)
        .where(func.lower(found).contains(name.strip().lower(), autoescape=True))
        .order_by(customers.c.customer_id)
    )
    return [
        {k: row[k] for k in ("customer_id", "name", "email", "customer_since")}
        for row in rows
    ]


@router.get("/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str, conn: DB) -> dict[str, Any]:
    """Get a customer with their policies, earlier claims and claims in the queue."""
    customer = fetch(conn, customers, customer_id)
    theirs = policies.c.data["customer_id"].as_string() == customer_id
    held = select(policies.c.data).where(theirs).order_by(policies.c.policy_id)
    return {
        **customer,
        "policies": list(conn.scalars(held)),
        "claims": queue(conn, customer_id),
    }
