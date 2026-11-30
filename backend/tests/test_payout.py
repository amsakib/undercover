import pytest
from sqlalchemy import update

from backend.db import engine
from backend.payout import Rules, work_out_payout
from backend.schemas import Benefit, Line
from backend.tables import settings

ECONOMY = {
    "per_item_limit": 150.0,
    "deductible": 100.0,
    "baggage_max": 750.0,
    "trip_delay_max": 300.0,
    "trip_cancellation_max": 1500.0,
    "emergency_medical_max": 25000.0,
}
RULES = Rules(
    plan=ECONOMY,
    electronics_plus_limit=1200.0,
    deductible_applies_to=["baggage", "emergency_medical"],
    meals_per_traveler_per_day=35.0,
    approval_limit=1000.0,
)


def policy(travelers=1, add_ons=(), trip_cost=2000.0):
    return {
        "travelers": ["T"] * travelers,
        "add_ons": list(add_ons),
        "trip": {"trip_cost": trip_cost},
    }


def line(amount, kind="item", quantity=1, nights=0, hours=0.0):
    return Line.model_validate(
        {
            "description": "Line",
            "amount": amount,
            "quantity": quantity,
            "kind": kind,
            "nights": nights,
            "hours": hours,
        }
    )


def payout(lines, benefit: Benefit = "baggage", paid_by_others=0.0, **kwargs):
    return work_out_payout(policy(**kwargs), RULES, benefit, lines, paid_by_others)[
        "payout"
    ]


def test_suitcase_and_three_t_shirts_less_the_airline():
    result = work_out_payout(
        policy(),
        RULES,
        "baggage",
        [line(239.99), line(74.97, quantity=3)],
        100,
    )
    assert result["payout"] == 24.97
    assert [s["amount"] for s in result["calculation"]] == [150, 74.97, -100, -100]


def test_electronics_with_and_without_electronics_plus():
    assert payout([line(900, "electronics")]) == 50
    assert payout([line(900, "electronics")], add_ons=["electronics_plus"]) == 750


def test_cash_is_capped_in_all():
    assert payout([line(80, "cash"), line(70, "cash")]) == 0
    assert payout([line(80, "cash"), line(70, "cash")], "trip_delay") == 100


def test_hotel_rooms_for_three_travelers():
    result = work_out_payout(
        policy(travelers=3), RULES, "trip_delay", [line(2000, "hotel", nights=2)], 0
    )
    assert result["calculation"][0]["amount"] == 1400
    assert result["payout"] == 300
    assert payout([line(1000, "hotel", nights=1)], "emergency_medical") == 250


def test_meals_without_receipts_over_a_30_hour_delay():
    assert payout([line(200, "meals_without_receipts", hours=30)], "trip_delay") == 70


def test_deductible_only_on_its_benefits():
    assert payout([line(120, "expense")], "trip_delay") == 120
    assert payout([line(120, "expense")], "emergency_medical") == 20


def test_trip_cancellation_capped_at_trip_cost():
    assert payout([line(1800, "expense")], "trip_cancellation", trip_cost=1200) == 1200


def test_nothing_left_to_pay():
    result = work_out_payout(policy(), RULES, "trip_delay", [line(50, "expense")], 80)
    assert result["payout"] == 0
    assert result["calculation"][-1]["step"] == "Nothing is left to pay"


@pytest.mark.parametrize(("amount", "needs"), [(1000, False), (1000.01, True)])
def test_needs_sign_off_over_the_limit(amount, needs):
    result = work_out_payout(
        policy(), RULES, "trip_cancellation", [line(amount, "expense")], 0
    )
    assert result["needs_sign_off"] is needs


BODY = {
    "benefit": "trip_delay",
    "lines": [
        {
            "description": "Hotel",
            "amount": 1000.01,
            "quantity": 1,
            "kind": "expense",
            "nights": 0,
            "hours": 0,
        }
    ],
    "paid_by_others": 0,
}


def test_work_out_payout_for_a_claim(client):
    result = client.post("/api/claims/CLM-1001/payout", json=BODY).json()
    assert result["payout"] == 800
    assert result["needs_sign_off"] is False
    assert client.get("/api/claims/CLM-1001").json()["status"] == "waiting"


def test_needs_sign_off_follows_the_stored_limit(client):
    company = {
        "payout_approval_limit": 500.0,
        "meal_allowance_without_receipts": {"amount": 35.0},
    }
    with engine().begin() as conn:
        conn.execute(
            update(settings).where(settings.c.key == "company").values(data=company)
        )
    result = client.post("/api/claims/CLM-1001/payout", json=BODY).json()
    assert result["needs_sign_off"] is True


def test_work_out_payout_unknown_claim(client):
    assert client.post("/api/claims/CLM-0000/payout", json=BODY).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"benefit": "pets"},
        {"lines": [{"description": "x", "amount": 1, "kind": "item"}]},
        {"lines": [{**BODY["lines"][0], "kind": "jewels"}]},
    ],
)
def test_work_out_payout_rejects_bad_input(client, change):
    response = client.post("/api/claims/CLM-1001/payout", json={**BODY, **change})
    assert response.status_code == 422
