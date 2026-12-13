"""The success criteria agreed for the pilot, as a finished table: each one's target,
its figure and whether it's met. Every figure comes from our records and is worked out
here, never by the model."""

from typing import Any, NamedTuple


class Row(NamedTuple):
    """One criterion: whether it's met, or None when nobody can say."""

    criterion: str
    target: str
    figure: str
    met: bool | None


def share(criterion: str, target: float, measured: float | None) -> Row:
    """A criterion on a share of the claims in the whole held-out set."""
    if measured is None:
        return Row(criterion, f"At least {target:.0%}", "No figure", None)
    return Row(
        criterion, f"At least {target:.0%}", f"{measured:.0%}", measured >= target
    )


def over_the_limit(limit: float, paid: int, signed_off: int) -> Row:
    """The criterion on the payouts over the approval limit, met when none has been paid
    yet."""
    figure = (
        f"{signed_off} of {paid} signed off"
        if paid
        else "None paid over the limit yet, so there is none to approve"
    )
    return Row(
        "Over the limit",
        f"Every payout over ${limit:,.2f} approved by a person",
        figure,
        signed_off == paid,
    )


def verdict(rows: list[Row]) -> str:
    """One line on whether all the criteria are met."""
    missed = [row.criterion for row in rows if row.met is False]
    if missed:
        return f"Not all three are met. Missed: {', '.join(missed)}."
    if any(row.met is None for row in rows):
        return (
            "We can't say whether all three are met without the evaluation's figures."
        )
    return "All three are met."


def report(
    targets: dict[str, Any], measures: dict[str, Any] | None, evaluation: str
) -> str:
    """The table and the line under it, with what became of the evaluation. Without its
    measures, the first two criteria have no figure."""
    found = measures or {}
    counted = targets["over_the_limit"]
    rows = [
        share(
            "Straight through",
            targets["straight_through_target"],
            found.get("straight_through"),
        ),
        share("Accuracy", targets["accuracy_target"], found.get("accuracy")),
        over_the_limit(
            targets["approval_limit"], counted["paid"], counted["signed_off"]
        ),
    ]
    said = {True: "Yes", False: "No", None: "Not known"}
    lines = [
        f"| {r.criterion} | {r.target} | {r.figure} | {said[r.met]} |" for r in rows
    ]
    table = ["| Criterion | Target | Figure | Met |", "|---|---|---|---|", *lines]
    return "\n".join([*table, "", verdict(rows), "", evaluation])
