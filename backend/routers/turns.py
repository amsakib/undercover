"""What the Copilot records of a turn as it works, with the handler's sign-in: each
step as it starts and ends, and the turn's end or its pause for a confirmation."""

from fastapi import APIRouter

from backend.auth import SignedIn
from backend.db import DB
from backend.schemas import TurnAnswer, TurnFailure, TurnPause, TurnStep, TurnStepEnd
from backend.turn_records import add_step, end_step, leave_work, working_turn

router = APIRouter(prefix="/api/turns/{turn_id}")


@router.post("/steps", operation_id="start_turn_step")
def start_turn_step(
    turn_id: int, step: TurnStep, handler: SignedIn, conn: DB
) -> dict[str, int]:
    """Record a step of a working turn as it starts."""
    working_turn(conn, turn_id, handler["handler_id"])
    step_id = add_step(conn, turn_id, step)
    conn.commit()
    return {"step_id": step_id}


@router.post("/steps/{step_id}/end", operation_id="end_turn_step")
def end_turn_step(
    turn_id: int, step_id: int, end: TurnStepEnd, handler: SignedIn, conn: DB
) -> dict[str, str]:
    """Record how a step of a working turn ended."""
    working_turn(conn, turn_id, handler["handler_id"])
    end_step(conn, turn_id, step_id, end)
    conn.commit()
    return {"status": "recorded"}


@router.post("/finish", operation_id="finish_turn")
def finish_turn(
    turn_id: int, answer: TurnAnswer, handler: SignedIn, conn: DB
) -> dict[str, str]:
    """End a turn with the Copilot's answer, its model calls and their cost."""
    turn = working_turn(conn, turn_id, handler["handler_id"])
    leave_work(conn, turn, "done", **answer.model_dump())
    conn.commit()
    return {"status": "recorded"}


@router.post("/pause", operation_id="pause_turn")
def pause_turn(
    turn_id: int, pause: TurnPause, handler: SignedIn, conn: DB
) -> dict[str, str]:
    """Have a turn wait for the handler's answer to a sign-off's confirmation card."""
    turn = working_turn(conn, turn_id, handler["handler_id"])
    values = pause.model_dump()
    leave_work(conn, turn, "waiting", confirming=values.pop("step_id"), **values)
    conn.commit()
    return {"status": "recorded"}


@router.post("/fail", operation_id="fail_turn")
def fail_turn(
    turn_id: int, failure: TurnFailure, handler: SignedIn, conn: DB
) -> dict[str, str]:
    """End a turn the Copilot couldn't finish, with the reason."""
    turn = working_turn(conn, turn_id, handler["handler_id"])
    leave_work(conn, turn, "failed", **failure.model_dump())
    conn.commit()
    return {"status": "recorded"}
