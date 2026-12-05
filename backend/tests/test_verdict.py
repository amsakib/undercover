"""The rule that keeps or rolls back a version, and the estimate of an
evaluation's cost, on measures worked out by hand."""

import pytest

from backend.verdict import estimate, keep_or_roll_back, price_ratio

SETTINGS = {
    "objectives": {"accuracy": 0.6, "grade": 1.0},
    "noise": {
        "accuracy": 0.1,
        "grade": 0.15,
        "cost_per_claim": 0.15,
        "seconds_per_claim": 0.15,
    },
    "tolerance": {
        "accuracy": 0.1,
        "grade": 0.15,
        "cost_per_claim": 1.0,
        "seconds_per_claim": 0.25,
    },
}
OLD = {"accuracy": 0.64, "grade": 2.0, "cost_per_claim": 0.01, "seconds_per_claim": 10}


def measures(**changes):
    return {**OLD, **changes}


def test_better_accuracy_at_a_higher_cost_is_kept():
    new = measures(accuracy=0.76, cost_per_claim=0.014, seconds_per_claim=11)
    assert keep_or_roll_back(new, OLD, SETTINGS) == (True, "accuracy improved")


def test_better_accuracy_but_much_slower_is_rolled_back():
    new = measures(accuracy=0.76, seconds_per_claim=13)
    assert keep_or_roll_back(new, OLD, SETTINGS) == (
        False,
        "seconds_per_claim got worse",
    )


def test_a_version_under_the_objectives_is_rolled_back():
    new = measures(accuracy=0.55, cost_per_claim=0.001)
    assert keep_or_roll_back(new, OLD, SETTINGS) == (
        False,
        "it missed the objectives on accuracy",
    )


def test_a_version_with_nothing_past_the_noise_is_rolled_back():
    new = measures(accuracy=0.7, grade=2.1, cost_per_claim=0.009)
    assert keep_or_roll_back(new, OLD, SETTINGS) == (
        False,
        "no measure improved by more than the noise",
    )


def test_a_version_with_no_grade_is_rolled_back():
    new = measures(accuracy=0.9, grade=None)
    assert keep_or_roll_back(new, OLD, SETTINGS) == (False, "it has no grade")


def test_a_version_whose_evaluations_were_stopped_is_rolled_back():
    assert keep_or_roll_back(None, OLD, SETTINGS) == (
        False,
        "its evaluations were stopped or refused",
    )


PRICES = {"cheap": (0.1, 0.5), "dear": (0.3, 2.5)}


def test_the_price_ratio_is_the_larger_of_input_and_output():
    assert price_ratio("dear", "cheap", PRICES) == pytest.approx(5.0)


def test_an_estimate_uses_the_models_own_highest_cost_per_claim():
    assert estimate(25, "cheap", "cheap", {"cheap": 0.004}, PRICES) == pytest.approx(
        0.1
    )


def test_a_model_with_no_runs_is_estimated_by_the_larger_price_ratio():
    assert estimate(25, "dear", "cheap", {"cheap": 0.004}, PRICES) == pytest.approx(0.5)


def test_with_no_runs_at_all_the_estimate_is_nothing():
    assert estimate(25, "dear", "cheap", {}, PRICES) == 0
