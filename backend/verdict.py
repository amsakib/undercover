"""The rule that keeps or rolls back a version, and the estimate of what an
evaluation will cost, as pure functions like the team's lab.

Accuracy and the grade are compared as differences, cost and time as fractions
of the old value.
"""

from typing import Any

DIFFERENCES = ("accuracy", "grade")
FRACTIONS = ("cost_per_claim", "seconds_per_claim")
RULE = (
    "A new version is kept when its average on the held-out set meets the "
    "objectives, at least one measure improves by more than its noise, and none "
    "gets worse by more than its tolerance. Accuracy and the grade are compared "
    "as differences, cost and time per claim as fractions of the old value."
)


def compare(
    new: dict[str, Any], old: dict[str, Any], settings: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """Which measures got better by more than the noise, and which got worse by
    more than the tolerance; a measure either side lacks isn't compared."""
    noise, tolerance = settings["noise"], settings["tolerance"]
    better, worse = [], []
    for name in (*DIFFERENCES, *FRACTIONS):
        if new.get(name) is None or old.get(name) is None:
            continue
        if name in DIFFERENCES:
            improved = new[name] > old[name] + noise[name]
            worsened = new[name] < old[name] - tolerance[name]
        else:
            improved = new[name] < old[name] * (1 - noise[name])
            worsened = new[name] > old[name] * (1 + tolerance[name])
        if improved:
            better.append(name)
        if worsened:
            worse.append(name)
    return better, worse


def keep_or_roll_back(
    new: dict[str, Any] | None, old: dict[str, Any] | None, settings: dict[str, Any]
) -> tuple[bool, str]:
    """Whether to keep a new version from its held-out average against the
    current version's, and why."""
    if new is None:
        return False, "its evaluations were stopped or refused"
    if new["grade"] is None:
        return False, "it has no grade"
    missed = [n for n, floor in settings["objectives"].items() if new[n] < floor]
    if missed:
        return False, f"it missed the objectives on {', '.join(missed)}"
    better, worse = compare(new, old or {}, settings)
    if worse:
        return False, f"{', '.join(worse)} got worse"
    if not better:
        return False, "no measure improved by more than the noise"
    return True, f"{', '.join(better)} improved"


def price_ratio(model: str, base: str, prices: dict[str, tuple[float, float]]) -> float:
    """How much dearer a model is than another, by the larger of the ratios of
    their input and output prices."""
    new, old = prices.get(model, (0.0, 0.0)), prices.get(base, (0.0, 0.0))
    ratios = [n / o for n, o in zip(new, old, strict=True) if o]
    return max(ratios, default=1.0)


def estimate(
    claims: int,
    model: str,
    current_model: str,
    highest: dict[str, float],
    prices: dict[str, tuple[float, float]],
) -> float:
    """An evaluation's likely cost: its claims times the highest cost per claim
    seen for its model, or for a model with no runs yet, the current model's
    scaled by the price ratio."""
    if model in highest:
        return claims * highest[model]
    base = highest.get(current_model, 0.0)
    return claims * base * price_ratio(model, current_model, prices)
