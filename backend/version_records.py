"""The claim agent's configuration in versions, and the improver's recipe in
versions: reading them, with who proposed and approved each one."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, Table, func, select

from backend.business_settings import model_used
from backend.documents import contents
from backend.tables import handlers, versions

AGENT_FIELDS = ("instructions", "model", "reasoning_effort")


def handler_names(conn: Connection) -> dict[str, str]:
    """Each handler's name by their id."""
    return {
        row.handler_id: row.data["name"]
        for row in conn.execute(select(handlers.c.handler_id, handlers.c.data))
    }


def named(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """A version or recipe with the name of the handler who approved it."""
    return {**row, "approved_by_name": names.get(row["approved_by"] or "")}


def current_version(conn: Connection) -> int:
    """The number of the current version."""
    return conn.execute(
        select(versions.c.version).where(versions.c.status == "current")
    ).scalar_one()


def latest(conn: Connection, table: Table) -> int:
    """The newest version in a table of versions."""
    return conn.execute(select(func.max(table.c.version))).scalar_one()


def row_of(conn: Connection, table: Table, version: int) -> dict[str, Any]:
    """One version of the configuration or the recipe, or a 404."""
    row = conn.execute(select(table).where(table.c.version == version)).first()
    if row is None:
        raise HTTPException(404, f"No version {version}")
    return dict(row._mapping)


def version_row(conn: Connection, version: int) -> dict[str, Any]:
    """One version of the configuration, or a 404."""
    return row_of(conn, versions, version)


def as_written(conn: Connection, version: int) -> dict[str, Any]:
    """A version's number, instructions, model and reasoning effort, as written."""
    row = version_row(conn, version)
    return {"version": version} | {k: row[k] for k in AGENT_FIELDS}


def version_model(conn: Connection, version: int) -> dict[str, str]:
    """The model and effort a version's claim agents run with."""
    row = version_row(conn, version)
    return model_used(row["model"], row["reasoning_effort"])


def for_agent(conn: Connection, version: int) -> dict[str, Any]:
    """What the claim agent works from in a version, and nothing else: its
    instructions end with the documents' contents, and its model is the one it runs
    with."""
    found = as_written(conn, version)
    return (
        found
        | version_model(conn, version)
        | {"instructions": f"{found['instructions']}\n\n{contents(conn)}"}
    )


def all_rows(conn: Connection, table: Table) -> list[dict[str, Any]]:
    """Every version in a table, newest first, named."""
    names = handler_names(conn)
    rows = conn.execute(select(table).order_by(table.c.version.desc()))
    return [named(dict(row._mapping), names) for row in rows]
