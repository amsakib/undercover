"""The platform's settings, kept in the database, and the models the claim agent
may use, from data/models.json.

Every part of the product reads the settings from here: the approval limit, the
business objectives, the noise and tolerance, the spending limit for a round and
the claim agents at once in a round's evaluations.
"""

import os
from typing import Any

from sqlalchemy import Connection, insert, select, update

from backend.clock import now
from backend.db import setting
from backend.schemas import PlatformSettings
from backend.seed import load
from backend.tables import handlers, settings, settings_changes

FREE_EFFORT = "default"


def platform(conn: Connection) -> dict[str, Any]:
    """The platform's settings as they stand."""
    return setting(conn, "platform")


def approval_limit(conn: Connection) -> float:
    """The payout above which a handler must sign off."""
    return platform(conn)["approval_limit"]


def models_allowed() -> list[dict[str, Any]]:
    """The models the claim agent may use, with their efforts and prices in dollars
    per million tokens; with MODEL_NAME set, that model alone, free."""
    name = os.getenv("MODEL_NAME")
    if name:
        return [
            {
                "model": name,
                "reasoning_efforts": [FREE_EFFORT],
                "input_price": 0.0,
                "output_price": 0.0,
            }
        ]
    return load("models.json")


def model_used(model: str, reasoning_effort: str) -> dict[str, str]:
    """The model and effort a claim agent runs with, as a run records them: those its
    version names, or the model in MODEL_NAME when it's set, with no effort set."""
    name = os.getenv("MODEL_NAME")
    if name:
        return {"model": name, "reasoning_effort": FREE_EFFORT}
    return {"model": model, "reasoning_effort": reasoning_effort}


def model_allowed(model: str, reasoning_effort: str) -> bool:
    """Whether a model at a reasoning effort is one of the models allowed."""
    return any(
        m["model"] == model and reasoning_effort in m["reasoning_efforts"]
        for m in models_allowed()
    )


def changes(conn: Connection) -> list[dict[str, Any]]:
    """Every change to the settings, newest first, with who made it."""
    rows = conn.execute(
        select(settings_changes, handlers.c.data["name"].as_string().label("name"))
        .outerjoin(handlers, handlers.c.handler_id == settings_changes.c.changed_by)
        .order_by(settings_changes.c.change_id.desc())
    )
    return [
        {
            "changed_by": row.changed_by,
            "changed_by_name": row.name,
            "changed_at": row.changed_at,
            "before": row.before,
            "after": row.after,
        }
        for row in rows
    ]


def change(conn: Connection, new: PlatformSettings, handler_id: str) -> None:
    """Change the settings, recording who changed them, when, and from what."""
    after = new.model_dump()
    conn.execute(
        insert(settings_changes).values(
            changed_by=handler_id, changed_at=now(), before=platform(conn), after=after
        )
    )
    conn.execute(
        update(settings).where(settings.c.key == "platform").values(data=after)
    )
