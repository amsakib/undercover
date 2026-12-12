"""Filling an empty database from the queue and records in data/, with the claim
for the security check, its policy and its customer from data/security/, and
the plans and the two documents from the context layer's files in context/."""

import json
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Connection, insert

from backend.clock import now
from backend.documents import seed_document
from backend.tables import (
    answer_key,
    claims,
    customers,
    handlers,
    held_out_claims,
    plans,
    policies,
    recipes,
    settings,
    versions,
    work_lock,
)

DATA = Path(__file__).parent.parent / "data"
CONTEXT = Path(__file__).parent.parent / "context"
INSTRUCTIONS = Path(__file__).parent / "instructions"
FIRST_MODEL = "openai/gpt-6-luna"
FIRST_EFFORT = "low"
FOUNDER = "UnderCover"
DOCUMENTS = ("policy_wording", "claims_manual")
ANSWER_KEYS = {
    "evaluation": "evals/decisions.json",
    "held_out": "evals/held_out_decisions.json",
}


def load(name: str) -> Any:
    """Read one JSON file from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def load_with_security(name: str) -> list[Any]:
    """Read one JSON list from data/ followed by its data/security/ records."""
    return load(name) + load(f"security/{name}")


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
                "reference": d["reference"],
                "tiny": d.get("tiny", False),
            }
            for eval_set, file in ANSWER_KEYS.items()
            for i, d in enumerate(load(file))
        ],
    )


def seed_versions(conn: Connection) -> None:
    """Make version 1 of the claim agent's configuration, the current one, and of
    the improver's recipe."""
    first = {
        "version": 1,
        "proposed_by": FOUNDER,
        "approved_by": None,
        "approved_at": None,
        "created_at": now(),
        "round_id": None,
    }
    conn.execute(
        insert(versions).values(
            **first,
            reason="The claim agent as it was before the improver",
            instructions=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
            model=FIRST_MODEL,
            reasoning_effort=FIRST_EFFORT,
            status="current",
        )
    )
    conn.execute(
        insert(recipes).values(
            **first,
            reason="The team's recipe from the lab",
            text=(INSTRUCTIONS / "recipe.md").read_text(encoding="utf-8"),
        )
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
            for i, c in enumerate(load_with_security("claims.json"))
        ],
    )
    for table, file in [
        (policies, "policies.json"),
        (customers, "customers.json"),
    ]:
        key = next(iter(table.primary_key)).name
        conn.execute(
            insert(table),
            [{key: r[key], "data": r} for r in load_with_security(file)],
        )
    conn.execute(
        insert(handlers),
        [
            {"handler_id": h["handler_id"], "email": h["email"], "data": h}
            for h in load("handlers.json")
        ],
    )
    plan_data = yaml.safe_load((CONTEXT / "plans.yaml").read_text(encoding="utf-8"))
    conn.execute(
        insert(plans), [{"plan": p["plan"], "data": p} for p in plan_data["plans"]]
    )
    for document in DOCUMENTS:
        text = (CONTEXT / f"{document}.md").read_text(encoding="utf-8")
        seed_document(conn, document, text)
    seed_evals(conn)
    seed_versions(conn)
    conn.execute(insert(work_lock).values(lock_id=1, taken_at=now()))
    company = load("company.json")
    limit = company.pop("payout_approval_limit")
    conn.execute(
        insert(settings),
        [
            {"key": "company", "data": company},
            {
                "key": "platform",
                "data": {"approval_limit": limit, **load("improvement.json")},
            },
            {"key": "add_ons", "data": plan_data["add_ons"]},
            {
                "key": "deductible_applies_to",
                "data": plan_data["deductible_applies_to"],
            },
        ],
    )
