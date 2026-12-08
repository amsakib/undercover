"""Rounds of improvement: handlers start and stop them and decide on the
improver's proposals, and the agent's service records how each round goes."""

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, insert, select, update

from backend import agent_service
from backend.auth import AgentKey, Approver, Handler
from backend.business_settings import model_allowed, platform
from backend.clock import now
from backend.db import DB
from backend.evaluation_records import create_copies, scored
from backend.round_records import (
    AWAITING,
    OPEN,
    WORKING,
    evaluations_needed,
    highest_cost_per_claim,
    open_round,
    prices,
    results,
    round_record,
    round_row,
    set_scores,
    set_size,
    spending,
    tried_version,
    version_scores,
)
from backend.run_records import create_run
from backend.schemas import (
    NewRecipe,
    NewVersion,
    Proposal,
    Rejection,
    RoundDecision,
    RoundEvaluation,
    RoundModelCall,
    RoundStage,
    RoundStart,
)
from backend.tables import model_calls, recipes, round_decisions, rounds, versions
from backend.verdict import estimate, keep_or_roll_back
from backend.version_records import current_version, latest, version_row

IMPROVER = "UnderCover Improver"

router = APIRouter(prefix="/api/rounds")


def set_round(conn: Connection, round_id: int, **values: Any) -> None:
    """Change a round's record."""
    conn.execute(update(rounds).where(rounds.c.round_id == round_id).values(**values))


def writable(conn: Connection, round_id: int) -> dict[str, Any]:
    """A round that is still open, or a 409: nothing is recorded once a round is
    stopped or finished."""
    row = round_row(conn, round_id)
    if row["stage"] not in OPEN:
        raise HTTPException(409, f"Round {round_id} is {row['stage']}")
    return row


def refuse_while_open(conn: Connection) -> None:
    """A 409 while a round is open."""
    found = open_round(conn)
    if found is not None:
        raise HTTPException(409, f"Round {found} is open")


def roll_back_tried(conn: Connection, round_id: int) -> None:
    """Roll back a version the round saved but never decided on."""
    conn.execute(
        update(versions)
        .where(versions.c.round_id == round_id, versions.c.status == "tried")
        .values(status="rolled_back")
    )


def end_round(conn: Connection, round_id: int, stage: str) -> None:
    """Finish or stop a round, rolling back a version it never decided on."""
    roll_back_tried(conn, round_id)
    set_round(conn, round_id, stage=stage, proposal=None, finished_at=now())


def approver_of(conn: Connection, round_id: int, kind: str) -> str:
    """The handler who approved a round's latest proposal of a kind, or a 409."""
    approver = conn.scalar(
        select(round_decisions.c.decided_by)
        .where(
            round_decisions.c.round_id == round_id,
            round_decisions.c.kind == kind,
            round_decisions.c.decision == "approved",
        )
        .order_by(round_decisions.c.decision_id.desc())
        .limit(1)
    )
    if approver is None:
        raise HTTPException(409, f"No {kind} has been approved in round {round_id}")
    return approver


def refuse_a_model_not_allowed(model: str, reasoning_effort: str) -> None:
    """A 409 for a model or effort outside the models allowed."""
    if not model_allowed(model, reasoning_effort):
        raise HTTPException(
            409,
            f"{model} at {reasoning_effort} isn't one of the models allowed. "
            "Choose from the models allowed.",
        )


def awaiting(conn: Connection, round_id: int) -> None:
    """A 409 unless a round has a proposal waiting for a handler."""
    stage = round_row(conn, round_id)["stage"]
    if stage not in AWAITING:
        raise HTTPException(409, f"Round {round_id} has no proposal waiting")


@router.post("/start", status_code=202, operation_id="start_round")
def start_round(handler: Approver, conn: DB) -> dict[str, str]:
    """Ask the agent's service to start a round, unless one is open."""
    refuse_while_open(conn)
    agent_service.start_round(handler["handler_id"])
    return {"status": "accepted"}


@router.post("/{round_id}/stop", operation_id="stop_round")
def stop_round(round_id: int, handler: Approver, conn: DB) -> dict[str, Any]:
    """Stop an open round: it records nothing more and starts no more claims."""
    writable(conn, round_id)
    end_round(conn, round_id, "stopped")
    conn.commit()
    return round_record(conn, round_id)


@router.post("/{round_id}/approve", status_code=202, operation_id="approve_proposal")
def approve_proposal(round_id: int, handler: Approver, conn: DB) -> dict[str, str]:
    """Pass an approval of the waiting proposal to the agent's service."""
    awaiting(conn, round_id)
    agent_service.decide_proposal(round_id, "approve", "", handler["handler_id"])
    return {"status": "accepted"}


@router.post("/{round_id}/reject", status_code=202, operation_id="reject_proposal")
def reject_proposal(
    round_id: int, rejection: Rejection, handler: Approver, conn: DB
) -> dict[str, str]:
    """Pass a rejection of the waiting proposal, with its reason, to the agent's
    service."""
    awaiting(conn, round_id)
    agent_service.decide_proposal(
        round_id, "reject", rejection.reason, handler["handler_id"]
    )
    return {"status": "accepted"}


@router.get("", operation_id="list_rounds", dependencies=[Handler])
def list_rounds(conn: DB) -> list[dict[str, Any]]:
    """List every round, newest first, with its stage, scores, verdict and cost."""
    ids = conn.scalars(select(rounds.c.round_id).order_by(rounds.c.round_id.desc()))
    return [round_record(conn, round_id) for round_id in ids]


@router.post(
    "/stop-working", operation_id="stop_working_rounds", dependencies=[AgentKey]
)
def stop_working_rounds(conn: DB) -> dict[str, int]:
    """Mark every round left working as stopped; a round waiting for a handler
    stays as it is."""
    ids = list(
        conn.scalars(select(rounds.c.round_id).where(rounds.c.stage.in_(WORKING)))
    )
    for round_id in ids:
        end_round(conn, round_id, "stopped")
    conn.commit()
    return {"stopped": len(ids)}


@router.get("/{round_id}", operation_id="get_round", dependencies=[AgentKey])
def get_round(round_id: int, conn: DB) -> dict[str, Any]:
    """Get one round with its waiting proposal as a diff, and its decisions."""
    return round_record(conn, round_id)


@router.post("", operation_id="create_round", dependencies=[AgentKey])
def create_round(start: RoundStart, conn: DB) -> dict[str, Any]:
    """Create a round with the settings and recipe as they stand, and say which
    first evaluations the current version still needs."""
    refuse_while_open(conn)
    round_id = conn.execute(
        insert(rounds)
        .values(
            recipe_version=latest(conn, recipes),
            settings=platform(conn),
            stage="first_evaluations",
            progress=0,
            started_by=start.started_by,
            started_at=now(),
        )
        .returning(rounds.c.round_id)
    ).scalar_one()
    thread_id = f"round-{round_id}-{uuid4().hex[:8]}"
    set_round(conn, round_id, thread_id=thread_id)
    conn.commit()
    current = current_version(conn)
    return {
        **round_record(conn, round_id),
        "current_version": current,
        "evaluations_needed": evaluations_needed(conn, current),
    }


@router.post(
    "/{round_id}/stage", operation_id="record_round_stage", dependencies=[AgentKey]
)
def record_round_stage(round_id: int, stage: RoundStage, conn: DB) -> dict[str, str]:
    """Record where a round has got to."""
    writable(conn, round_id)
    set_round(conn, round_id, **stage.model_dump())
    conn.commit()
    return {"status": "recorded"}


@router.post(
    "/{round_id}/proposal", operation_id="record_proposal", dependencies=[AgentKey]
)
def record_proposal(round_id: int, proposal: Proposal, conn: DB) -> dict[str, Any]:
    """Record a proposal waiting for a handler; a change outside the models allowed
    is refused."""
    writable(conn, round_id)
    if proposal.kind == "change":
        refuse_a_model_not_allowed(proposal.model, proposal.reasoning_effort)
    stage = "awaiting_change" if proposal.kind == "change" else "awaiting_recipe"
    set_round(conn, round_id, proposal=proposal.model_dump(), stage=stage)
    conn.commit()
    return round_record(conn, round_id)


@router.post(
    "/{round_id}/decisions",
    operation_id="record_round_decision",
    dependencies=[AgentKey],
)
def record_round_decision(
    round_id: int, decision: RoundDecision, conn: DB
) -> dict[str, Any]:
    """Record a handler's approval or rejection of the waiting proposal."""
    row = writable(conn, round_id)
    awaiting(conn, round_id)
    conn.execute(
        insert(round_decisions).values(
            round_id=round_id,
            kind=row["proposal"]["kind"],
            proposal=row["proposal"],
            decision="approved" if decision.decision == "approve" else "rejected",
            reason=decision.reason,
            decided_by=decision.handler_id,
            decided_at=now(),
        )
    )
    set_round(conn, round_id, proposal=None, stage="improver_working")
    conn.commit()
    return round_record(conn, round_id)


@router.post(
    "/{round_id}/versions", operation_id="save_version", dependencies=[AgentKey]
)
def save_version(round_id: int, new: NewVersion, conn: DB) -> dict[str, int]:
    """Save an approved change as a new version, to be tried."""
    writable(conn, round_id)
    refuse_a_model_not_allowed(new.model, new.reasoning_effort)
    approver = approver_of(conn, round_id, "change")
    version = latest(conn, versions) + 1
    conn.execute(
        insert(versions).values(
            version=version,
            **new.model_dump(),
            proposed_by=IMPROVER,
            approved_by=approver,
            approved_at=now(),
            created_at=now(),
            round_id=round_id,
            status="tried",
        )
    )
    set_round(conn, round_id, version_tried=version, reason=new.reason)
    conn.commit()
    return {"version": version}


@router.post("/{round_id}/recipes", operation_id="save_recipe", dependencies=[AgentKey])
def save_recipe(round_id: int, new: NewRecipe, conn: DB) -> dict[str, int]:
    """Save an approved recipe as the recipe's next version."""
    writable(conn, round_id)
    approver = approver_of(conn, round_id, "recipe")
    version = latest(conn, recipes) + 1
    conn.execute(
        insert(recipes).values(
            version=version,
            text=new.recipe,
            reason=new.reason,
            proposed_by=IMPROVER,
            approved_by=approver,
            approved_at=now(),
            created_at=now(),
            round_id=round_id,
        )
    )
    conn.commit()
    return {"version": version}


@router.post(
    "/{round_id}/evaluations",
    operation_id="create_round_evaluation",
    dependencies=[AgentKey],
)
def create_round_evaluation(
    round_id: int, start: RoundEvaluation, conn: DB
) -> dict[str, Any]:
    """Create an evaluation of a version for a round, refused when it is likely to
    cost more than what's left of the round's spending limit."""
    row = writable(conn, round_id)
    version_row(conn, start.version)
    current = version_row(conn, current_version(conn))
    likely = estimate(
        set_size(conn, start.eval_set),
        start.model,
        current["model"],
        highest_cost_per_claim(conn),
        prices(),
    )
    left = spending(conn, round_id)["left"]
    if likely > left:
        raise HTTPException(
            409,
            f"Refused: the evaluation could cost about ${likely:.2f} and "
            f"${left:.2f} of the round's spending limit is left",
        )
    run_id = create_run(
        conn,
        kind="evaluation",
        concurrency=row["settings"]["agents_at_once"],
        tiny=False,
        round_id=round_id,
        **start.model_dump(),
    )
    create_copies(conn, run_id, start.eval_set, False)
    conn.commit()
    return scored(conn, run_id)


@router.post(
    "/{round_id}/verdict", operation_id="record_verdict", dependencies=[AgentKey]
)
def record_verdict(round_id: int, conn: DB) -> dict[str, Any]:
    """Keep or roll back the version the round tried, by the rule, comparing its
    held-out average with the current version's."""
    row = writable(conn, round_id)
    version = tried_version(conn, round_id)
    if version is None:
        raise HTTPException(409, f"Round {round_id} has no version to decide on")
    current = current_version(conn)
    tried = set_scores(conn, version, "held_out")
    after = tried["measures"] if tried["runs"] == 2 else None  # noqa: PLR2004
    before = version_scores(conn, current)["held_out"]["measures"]
    keep, why = keep_or_roll_back(after, before, row["settings"])
    if keep:
        conn.execute(
            update(versions).where(versions.c.version == current).values(status="kept")
        )
    conn.execute(
        update(versions)
        .where(versions.c.version == version)
        .values(status="current" if keep else "rolled_back")
    )
    verdict = "kept" if keep else "rolled_back"
    set_round(
        conn,
        round_id,
        before=before,
        after=after,
        verdict=verdict,
        why=why,
        stage="verdict",
    )
    conn.commit()
    return round_record(conn, round_id)


@router.post(
    "/{round_id}/model-calls",
    operation_id="record_round_model_call",
    dependencies=[AgentKey],
)
def record_round_model_call(
    round_id: int, call: RoundModelCall, conn: DB
) -> dict[str, str]:
    """Record one of the improver's model calls with its round."""
    round_row(conn, round_id)
    conn.execute(
        insert(model_calls).values(
            claim_id=None, run_id=None, round_id=round_id, at=now(), **call.model_dump()
        )
    )
    conn.commit()
    return {"status": "recorded"}


@router.get("/{round_id}/results", operation_id="read_results", dependencies=[AgentKey])
def read_results(round_id: int, conn: DB) -> dict[str, Any]:
    """Get what the improver sees in a round: from the held-out set, the scores
    only."""
    return results(conn, round_id)


@router.get(
    "/{round_id}/spending", operation_id="get_round_spending", dependencies=[AgentKey]
)
def get_round_spending(round_id: int, conn: DB) -> dict[str, Any]:
    """Get what a round has spent, its limit, what's left and whether it stopped."""
    return spending(conn, round_id)


@router.post("/{round_id}/finish", operation_id="finish_round", dependencies=[AgentKey])
def finish_round(round_id: int, conn: DB) -> dict[str, Any]:
    """Finish a round; a stopped one stays stopped."""
    if round_row(conn, round_id)["stage"] in OPEN:
        end_round(conn, round_id, "finished")
        conn.commit()
    return round_record(conn, round_id)
