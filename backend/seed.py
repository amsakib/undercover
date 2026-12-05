"""Filling an empty database from the queue and records in data/."""

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, insert

from backend.tables import (
    answer_key,
    claims,
    customers,
    documents,
    handlers,
    held_out_claims,
    plans,
    policies,
    sections,
    settings,
)

DATA = Path(__file__).parent.parent / "data"
DOCUMENTS = {"wording": "policy_wording.md", "manual": "claims_manual.md"}
ANSWER_KEYS = {
    "evaluation": "evals/decisions.json",
    "held_out": "evals/held_out_decisions.json",
}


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


def seed_evals(conn: Connection) -> None:
    """Store the held-out claims, out of the queue, and the handlers' decisions on
    both labelled sets, which only the scoring reads."""
    conn.execute(
        insert(held_out_claims),
        [
            {"claim_id": c["claim_id"], "data": c}
            for c in load("evals/held_out_claims.json")
        ],
    )
    conn.execute(
        insert(answer_key),
        [
            {
                "eval_set": eval_set,
                "claim_id": d["claim_id"],
                "position": i,
                "decision": d["decision"],
                "payout": d["payout"],
                "reason": d["reason"],
                "tiny": d.get("tiny", False),
            }
            for eval_set, file in ANSWER_KEYS.items()
            for i, d in enumerate(load(file))
        ],
    )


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
                "evaluation_id": None,
                "copy_of": None,
                "data": c,
            }
            for i, c in enumerate(load("claims.json"))
        ],
    )
    for table, file in [
        (policies, "policies.json"),
        (customers, "customers.json"),
    ]:
        key = next(iter(table.primary_key)).name
        conn.execute(insert(table), [{key: r[key], "data": r} for r in load(file)])
    conn.execute(
        insert(handlers),
        [
            {"handler_id": h["handler_id"], "email": h["email"], "data": h}
            for h in load("handlers.json")
        ],
    )
    plan_data = load("plans.json")
    conn.execute(
        insert(plans), [{"plan": p["plan"], "data": p} for p in plan_data["plans"]]
    )
    for document, file in DOCUMENTS.items():
        seed_document(conn, document, (DATA / file).read_text(encoding="utf-8"))
    seed_evals(conn)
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
