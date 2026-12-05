"""Scoring an evaluation against the handlers' decisions, with the measures from
the team's labs."""

from typing import Any

WRONGFUL_DECLINE = 1500.0
NEEDLESS_REFERRAL = 50.0
PAYOUT_TOLERANCE = 1.0


def agent_answer(decision: dict[str, Any] | None) -> dict[str, Any]:
    """The agent's decision and payout; a claim it didn't decide is a referral."""
    if decision is None:
        return {"decision": "refer", "payout": 0.0}
    return {"decision": decision["decision"], "payout": decision["payout"]}


def is_right(answer: dict[str, Any], expected: dict[str, Any]) -> bool:
    """The decision matches the handler's and the payout is within a dollar."""
    return (
        answer["decision"] == expected["decision"]
        and abs(answer["payout"] - expected["payout"]) <= PAYOUT_TOLERANCE
    )


def mistake_cost(answer: dict[str, Any], expected: dict[str, Any]) -> float:
    """What the agent's answer costs UnderCover against the handler's decision."""
    if answer["decision"] == expected["decision"]:
        if answer["decision"] == "approve":
            return abs(answer["payout"] - expected["payout"])
        return 0.0
    if answer["decision"] == "decline":
        return WRONGFUL_DECLINE
    if answer["decision"] == "approve":
        return answer["payout"]
    return NEEDLESS_REFERRAL


def average_grade(rows: list[dict[str, Any]]) -> float | None:
    """The judge's average score over the graded claims, or None with none."""
    scores = [r["grade"]["score"] for r in rows if r["grade"]]
    return sum(scores) / len(scores) if scores else None


def measures(rows: list[dict[str, Any]], run_seconds: float) -> dict[str, Any]:
    """The measures of a scored run: quality, the judge's grade, model cost, the
    judge's cost and time.

    Each row has the agent's answer, the handler's, the judge's grade if any, and
    the claim's cost and time.
    """
    count = len(rows)
    return {
        "decision_accuracy": sum(
            r["agent"]["decision"] == r["handler"]["decision"] for r in rows
        )
        / count,
        "accuracy": sum(is_right(r["agent"], r["handler"]) for r in rows) / count,
        "cost_of_mistakes": sum(mistake_cost(r["agent"], r["handler"]) for r in rows),
        "straight_through": sum(r["agent"]["decision"] != "refer" for r in rows)
        / count,
        "grade": average_grade(rows),
        "cost_per_claim": sum(r["cost"] for r in rows) / count,
        "judge_cost": sum(r["grade"]["cost"] for r in rows if r["grade"]),
        "seconds_per_claim": sum(r["seconds"] for r in rows) / count,
        "run_seconds": run_seconds,
    }
