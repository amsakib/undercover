"""The handlers' conversations with the Copilot: whose each one is, and one turn at a
time in each."""

from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import Connection, func, insert, select, update

from backend.clock import now
from backend.tables import conversations, turns
from backend.turn_records import latest_turn, standing, start_turn, turn_records

TITLE_LIMIT = 120
BUSY = {
    "working": "The Copilot is still working on your last message",
    "waiting": "Please answer the confirmation first",
}


def create_conversation(conn: Connection, handler_id: str, question: str) -> str:
    """Create a handler's conversation, titled with its first question. Its id also
    names its Runtime session and its Memory session."""
    conversation_id = str(uuid4())
    conn.execute(
        insert(conversations).values(
            conversation_id=conversation_id,
            handler_id=handler_id,
            title=" ".join(question.split())[:TITLE_LIMIT],
            started_at=now(),
            asked_at=now(),
        )
    )
    return conversation_id


def require_conversation(
    conn: Connection, conversation_id: str, handler_id: str
) -> dict[str, Any]:
    """A handler's conversation, or a 404, the same for another handler's as for one
    that doesn't exist."""
    row = conn.execute(
        select(
            conversations.c.conversation_id,
            conversations.c.title,
            conversations.c.started_at,
        ).where(
            conversations.c.conversation_id == conversation_id,
            conversations.c.handler_id == handler_id,
        )
    ).first()
    if row is None:
        raise HTTPException(404, f"No conversation {conversation_id}")
    return dict(row._mapping)


def conversations_of(conn: Connection, handler_id: str) -> list[dict[str, Any]]:
    """A handler's conversations, newest first."""
    rows = conn.execute(
        select(
            conversations.c.conversation_id,
            conversations.c.title,
            conversations.c.started_at,
        )
        .join(turns, turns.c.conversation_id == conversations.c.conversation_id)
        .where(conversations.c.handler_id == handler_id)
        .group_by(conversations.c.conversation_id)
        .order_by(func.min(turns.c.turn_id).desc())
    )
    return [dict(row._mapping) for row in rows]


def conversation_record(
    conn: Connection, conversation_id: str, handler_id: str
) -> dict[str, Any]:
    """A handler's conversation with its turns."""
    found = require_conversation(conn, conversation_id, handler_id)
    return {**found, "turns": turn_records(conn, conversation_id)}


def next_turn(conn: Connection, conversation_id: str, message: str) -> int:
    """Start a conversation's next turn, or raise a 409 while one is working or
    waiting. Writing the conversation's row first has a second message wait until this
    one's transaction ends."""
    conn.execute(
        update(conversations)
        .where(conversations.c.conversation_id == conversation_id)
        .values(asked_at=now())
    )
    latest = latest_turn(conn, conversation_id)
    if latest is not None and (busy := BUSY.get(standing(latest))):
        raise HTTPException(409, busy)
    return start_turn(conn, conversation_id, message)
