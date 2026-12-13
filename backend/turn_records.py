"""One turn of a conversation with the Copilot: where it stands, its steps, and how it
ends.

A turn is working, waiting for a confirmation, done or failed. One that has worked for
too long counts as stopped: nothing marks it, since that's worked out whenever the turn
is read, and nothing more is recorded on it.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, Row, insert, select, update

from backend.clock import moment, seconds_since
from backend.schemas import TurnStep, TurnStepEnd
from backend.tables import conversations, turn_steps, turns

WORKING_MINUTES = 20
STOPPED = f"It was still working after {WORKING_MINUTES} minutes, so it was stopped."
CUT_SHORT = "The turn ended before this finished."
OPEN = ("working", "waiting")

TurnRow = Row[*tuple[Any, ...]]


def standing(turn: TurnRow) -> str:
    """Where a turn stands: as recorded, or stopped once it has worked for too long
    since it started or was last answered."""
    late = seconds_since(turn.working_since) > WORKING_MINUTES * 60
    return "stopped" if turn.status == "working" and late else turn.status


def worked(turn: TurnRow) -> float:
    """The seconds a turn has worked so far, without its waits for a confirmation."""
    if standing(turn) == "working":
        return turn.seconds + seconds_since(turn.working_since)
    return turn.seconds


def latest_turn(conn: Connection, conversation_id: str) -> TurnRow | None:
    """A conversation's latest turn, if it has any."""
    return conn.execute(
        select(turns)
        .where(turns.c.conversation_id == conversation_id)
        .order_by(turns.c.turn_id.desc())
        .limit(1)
    ).first()


def start_turn(conn: Connection, conversation_id: str, message: str) -> int:
    """Start a turn on a handler's message."""
    started = moment()
    return conn.execute(
        insert(turns)
        .values(
            conversation_id=conversation_id,
            message=message,
            status="working",
            started_at=started,
            working_since=started,
            seconds=0.0,
            model_calls=0,
            cost=0.0,
        )
        .returning(turns.c.turn_id)
    ).scalar_one()


def working_turn(conn: Connection, turn_id: int, handler_id: str) -> TurnRow:
    """A handler's turn that is still working, or a 404, or a 409 saying where it
    stands."""
    turn = conn.execute(
        select(turns)
        .join(conversations, conversations.c.conversation_id == turns.c.conversation_id)
        .where(turns.c.turn_id == turn_id, conversations.c.handler_id == handler_id)
    ).first()
    if turn is None:
        raise HTTPException(404, f"No turn {turn_id}")
    if standing(turn) != "working":
        raise HTTPException(409, f"Turn {turn_id} is {standing(turn)}")
    return turn


def leave_work(conn: Connection, turn: TurnRow, status: str, **values: Any) -> None:
    """End or pause a working turn, adding the time it has worked since it started or
    was last answered, or raise a 409 if it has just ended."""
    left = conn.execute(
        update(turns)
        .where(turns.c.turn_id == turn.turn_id, turns.c.status == "working")
        .values(status=status, seconds=worked(turn), **values)
    )
    if not left.rowcount:
        raise HTTPException(409, f"Turn {turn.turn_id} has ended")


def answer_card(conn: Connection, conversation_id: str, step_id: int) -> int:
    """Set the turn waiting on a confirmation to work again, its sign-off counting its
    time from now, or raise a 409. Of two answers at once only one finds it waiting."""
    now = moment()
    turn_id = conn.execute(
        update(turns)
        .where(
            turns.c.conversation_id == conversation_id,
            turns.c.status == "waiting",
            turns.c.confirming == step_id,
        )
        .values(status="working", working_since=now)
        .returning(turns.c.turn_id)
    ).scalar()
    if turn_id is None:
        raise HTTPException(409, "This confirmation has already been answered")
    conn.execute(
        update(turn_steps).where(turn_steps.c.step_id == step_id).values(started_at=now)
    )
    return turn_id


def wait_again(conn: Connection, turn_id: int) -> None:
    """Put a turn back to waiting for its confirmation, when the answer wasn't taken."""
    conn.execute(
        update(turns)
        .where(turns.c.turn_id == turn_id, turns.c.status == "working")
        .values(status="waiting")
    )


def add_step(conn: Connection, turn_id: int, step: TurnStep) -> int:
    """Record a step as the Copilot starts it."""
    return conn.execute(
        insert(turn_steps)
        .values(
            turn_id=turn_id,
            status="working",
            started_at=moment(),
            **step.model_dump(),
        )
        .returning(turn_steps.c.step_id)
    ).scalar_one()


def end_step(conn: Connection, turn_id: int, step_id: int, end: TurnStepEnd) -> None:
    """Record how a step ended and the time it took, or raise a 404 for a step that
    isn't going on this turn."""
    going = (
        turn_steps.c.step_id == step_id,
        turn_steps.c.turn_id == turn_id,
        turn_steps.c.status == "working",
    )
    started = conn.scalar(select(turn_steps.c.started_at).where(*going))
    if started is None:
        raise HTTPException(404, f"No step {step_id} going on turn {turn_id}")
    conn.execute(
        update(turn_steps)
        .where(*going)
        .values(seconds=seconds_since(started), **end.model_dump())
    )


def step_record(row: TurnRow, turn_status: str) -> dict[str, Any]:
    """One step as the sidebar shows it: still going, waiting with its turn, or cut
    short if its turn ended first."""
    step = {k: v for k, v in row._mapping.items() if k != "turn_id"}
    if row.status != "working":
        return step
    if turn_status not in OPEN:
        return step | {"status": "failed", "result": CUT_SHORT}
    waited = 0.0 if turn_status == "waiting" else seconds_since(row.started_at)
    return step | {"status": turn_status, "seconds": waited}


def turn_record(turn: TurnRow, steps: list[TurnRow]) -> dict[str, Any]:
    """One turn with its steps, and its card while it waits for a confirmation."""
    status = standing(turn)
    waiting = status == "waiting"
    card = {"step_id": turn.confirming, **turn.card} if waiting else None
    return {
        "turn_id": turn.turn_id,
        "message": turn.message,
        "status": status,
        "started_at": turn.started_at,
        "seconds": worked(turn),
        "answer": turn.answer,
        "reason": STOPPED if status == "stopped" else turn.reason,
        "model_calls": turn.model_calls,
        "cost": turn.cost,
        "confirmation": card,
        "steps": [step_record(step, status) for step in steps],
    }


def turn_records(conn: Connection, conversation_id: str) -> list[dict[str, Any]]:
    """A conversation's turns in order, each with its steps."""
    found = conn.execute(
        select(turns)
        .where(turns.c.conversation_id == conversation_id)
        .order_by(turns.c.turn_id)
    ).all()
    steps: dict[int, list[TurnRow]] = {turn.turn_id: [] for turn in found}
    for step in conn.execute(
        select(turn_steps)
        .where(turn_steps.c.turn_id.in_(steps))
        .order_by(turn_steps.c.step_id)
    ):
        steps[step.turn_id].append(step)
    return [turn_record(turn, steps[turn.turn_id]) for turn in found]
