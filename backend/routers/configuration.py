"""The claim agent's configuration, in versions: its instructions, model and
reasoning effort."""

from typing import Any

from fastapi import APIRouter

from backend.auth import AgentKey, Handler
from backend.db import DB
from backend.diffs import diff
from backend.round_records import version_scores
from backend.tables import versions
from backend.version_records import (
    all_rows,
    current_version,
    for_agent,
    handler_names,
    named,
    version_row,
)

router = APIRouter(prefix="/api/configuration")


@router.get("", operation_id="get_configuration", dependencies=[Handler])
def get_configuration(conn: DB) -> dict[str, Any]:
    """Get the current version, and every version newest first with its scores."""
    rows = all_rows(conn, versions)
    return {
        "current": current_version(conn),
        "versions": [
            {**row, "scores": version_scores(conn, row["version"])} for row in rows
        ],
    }


@router.get("/versions/{version}", operation_id="get_version", dependencies=[Handler])
def get_version(version: int, conn: DB) -> dict[str, Any]:
    """Get one version in full, with what it changed from the one before."""
    row = named(version_row(conn, version), handler_names(conn))
    if version == 1:
        return {**row, "before": None, "diff": []}
    before = version_row(conn, version - 1)
    return {
        **row,
        "before": {k: before[k] for k in ("model", "reasoning_effort")},
        "diff": diff(before["instructions"], row["instructions"]),
    }


@router.get(
    "/versions/{version}/agent",
    operation_id="get_version_for_agent",
    dependencies=[AgentKey],
)
def get_version_for_agent(version: int, conn: DB) -> dict[str, Any]:
    """Get what the claim agent works from in a version: its instructions, model
    and reasoning effort."""
    return for_agent(conn, version)


@router.get(
    "/current/agent",
    operation_id="get_current_version_for_agent",
    dependencies=[AgentKey],
)
def get_current_version_for_agent(conn: DB) -> dict[str, Any]:
    """Get what the claim agent works from in the current version."""
    return for_agent(conn, current_version(conn))
