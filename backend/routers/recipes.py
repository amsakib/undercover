"""The improver's recipe, in versions."""

from typing import Any

from fastapi import APIRouter

from backend.auth import AgentOrHandler, Handler
from backend.db import DB
from backend.diffs import diff
from backend.tables import recipes
from backend.version_records import all_rows, handler_names, named, row_of

router = APIRouter(prefix="/api/recipes")


@router.get("", operation_id="list_recipes", dependencies=[Handler])
def list_recipes(conn: DB) -> list[dict[str, Any]]:
    """List every version of the recipe, newest first."""
    return all_rows(conn, recipes)


@router.get("/{version}", operation_id="get_recipe", dependencies=[AgentOrHandler])
def get_recipe(version: int, conn: DB) -> dict[str, Any]:
    """Get one version of the recipe, with what it changed from the one before."""
    row = named(row_of(conn, recipes, version), handler_names(conn))
    before = "" if version == 1 else row_of(conn, recipes, version - 1)["text"]
    return {**row, "diff": [] if version == 1 else diff(before, row["text"])}
