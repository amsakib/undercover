"""The platform's settings, which a handler who can sign off over the limit can
change, and the models the claim agent may use."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import Connection

from backend.auth import Approver, Handler
from backend.business_settings import change, changes, models_allowed, platform
from backend.db import DB
from backend.schemas import PlatformSettings

router = APIRouter(prefix="/api/settings")


def settings_record(conn: Connection) -> dict[str, Any]:
    """The settings, the models allowed and every change made."""
    return {
        "settings": platform(conn),
        "models_allowed": models_allowed(),
        "changes": changes(conn),
    }


@router.get("", operation_id="get_settings", dependencies=[Handler])
def get_settings(conn: DB) -> dict[str, Any]:
    """Get the settings, the models allowed and the changes made, newest first."""
    return settings_record(conn)


@router.post("", operation_id="change_settings")
def change_settings(
    new: PlatformSettings, handler: Approver, conn: DB
) -> dict[str, Any]:
    """Change every setting at once as the signed-in handler, recording the change."""
    change(conn, new, handler["handler_id"])
    conn.commit()
    return settings_record(conn)
