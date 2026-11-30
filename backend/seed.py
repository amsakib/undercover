"""Filling an empty database from the queue and records in data/."""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, insert

from backend.tables import (
    claims,
    customers,
    documents,
    handlers,
    plans,
    policies,
    sections,
    settings,
)

DATA = Path(__file__).parent.parent / "data"
DOCUMENTS = {"wording": "policy_wording.md", "manual": "claims_manual.md"}


def load(name: str) -> Any:
    """Read one JSON file from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed_document(conn: Connection, document: str, text: str) -> None:
    """Store a markdown document split into its numbered ## sections."""
    head, *parts = text.split("\n## ")
    title, _, intro = head.removeprefix("# ").partition("\n")
    conn.execute(
        insert(documents).values(document=document, title=title, intro=intro.strip())
    )
    rows = []
    for position, part in enumerate(parts):
        heading, _, body = part.partition("\n")
        section, _, name = heading.partition(". ")
        rows.append(
            {
                "document": document,
                "section": section,
                "position": position,
                "title": name,
                "text": body.strip(),
            }
        )
    conn.execute(insert(sections), rows)


def seed(conn: Connection) -> None:
    """Fill an empty database from the queue and records in data/."""
    conn.execute(
        insert(claims),
        [
            {
                "claim_id": c["claim_id"],
                "position": i,
                "status": "waiting",
                "attempts": 0,
                "customer_id": c["customer_id"],
                "thread_id": None,
                "data": c,
            }
            for i, c in enumerate(load("claims.json"))
        ],
    )
    for table, file in [
        (policies, "policies.json"),
        (customers, "customers.json"),
        (handlers, "handlers.json"),
    ]:
        key = next(iter(table.primary_key)).name
        conn.execute(insert(table), [{key: r[key], "data": r} for r in load(file)])
    plan_data = load("plans.json")
    conn.execute(
        insert(plans), [{"plan": p["plan"], "data": p} for p in plan_data["plans"]]
    )
    for document, file in DOCUMENTS.items():
        seed_document(conn, document, (DATA / file).read_text(encoding="utf-8"))
    conn.execute(
        insert(settings),
        [
            {"key": "company", "data": load("company.json")},
            {"key": "add_ons", "data": plan_data["add_ons"]},
            {
                "key": "deductible_applies_to",
                "data": plan_data["deductible_applies_to"],
            },
        ],
    )
