"""A handler's conversations with the Copilot, as the dashboard's sidebar uses them.

Each route writes the records and commits before it asks the Copilot, which starts by
asking the app who is signed in.
"""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection

from backend import copilot_service
from backend.auth import SignedIn, SignIn
from backend.conversation_records import (
    conversation_record,
    conversations_of,
    create_conversation,
    next_turn,
    require_conversation,
)
from backend.db import DB
from backend.schemas import ConfirmationAnswer, Message
from backend.turn_records import answer_card, leave_work, wait_again, working_turn

router = APIRouter(prefix="/api/conversations")


def ask_the_copilot(
    conn: Connection,
    conversation_id: str,
    message: str,
    sign_in: SignIn,
    handler_id: str,
) -> dict[str, Any]:
    """Start a conversation's next turn and ask the Copilot to work it. A turn it
    doesn't take has failed, with the reason."""
    turn_id = next_turn(conn, conversation_id, message)
    conn.commit()
    refused = copilot_service.work_turn(
        conversation_id, turn_id, message, sign_in.credentials
    )
    if refused:
        turn = working_turn(conn, turn_id, handler_id)
        leave_work(conn, turn, "failed", reason=refused)
        conn.commit()
    return {"conversation_id": conversation_id, "turn_id": turn_id}


@router.post("/start", status_code=202, operation_id="start_conversation")
def start_conversation(
    asked: Message, handler: SignedIn, sign_in: SignIn, conn: DB
) -> dict[str, Any]:
    """Start a conversation with its first message."""
    handler_id = handler["handler_id"]
    conversation_id = create_conversation(conn, handler_id, asked.message)
    return ask_the_copilot(conn, conversation_id, asked.message, sign_in, handler_id)


@router.get("", operation_id="list_conversations")
def list_conversations(handler: SignedIn, conn: DB) -> list[dict[str, Any]]:
    """List the signed-in handler's conversations, newest first."""
    return conversations_of(conn, handler["handler_id"])


@router.get("/{conversation_id}", operation_id="get_conversation")
def get_conversation(
    conversation_id: str, handler: SignedIn, conn: DB
) -> dict[str, Any]:
    """Get one of the signed-in handler's conversations, with its turns and steps."""
    return conversation_record(conn, conversation_id, handler["handler_id"])


@router.post(
    "/{conversation_id}/messages", status_code=202, operation_id="send_message"
)
def send_message(
    conversation_id: str,
    asked: Message,
    handler: SignedIn,
    sign_in: SignIn,
    conn: DB,
) -> dict[str, Any]:
    """Send a conversation its next message, unless a turn is working or waiting."""
    handler_id = handler["handler_id"]
    require_conversation(conn, conversation_id, handler_id)
    return ask_the_copilot(conn, conversation_id, asked.message, sign_in, handler_id)


@router.post(
    "/{conversation_id}/confirmation",
    status_code=202,
    operation_id="answer_confirmation",
)
def answer_confirmation(
    conversation_id: str,
    answer: ConfirmationAnswer,
    handler: SignedIn,
    sign_in: SignIn,
    conn: DB,
) -> dict[str, Any]:
    """Answer the confirmation a conversation waits for; an answer the Copilot doesn't
    take leaves it waiting."""
    require_conversation(conn, conversation_id, handler["handler_id"])
    turn_id = answer_card(conn, conversation_id, answer.step_id)
    conn.commit()
    refused = copilot_service.answer_confirmation(
        conversation_id, turn_id, answer.confirmed, sign_in.credentials
    )
    if refused:
        wait_again(conn, turn_id)
        conn.commit()
        raise HTTPException(503, refused)
    return {"conversation_id": conversation_id, "turn_id": turn_id}
