"""A sign-off: the card from our records, the handler's answer, and what's paid."""

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import func, select

from agent.copilot import api
from agent.copilot.turns import CUT_SHORT
from agent.tests.copilot.playing import (
    answered,
    asked,
    held,
    scripted,
    tool_answers,
)
from agent.tests.stubs import call
from backend.db import engine
from backend.main import app
from backend.tables import payments
from backend.tests import records
from backend.tests.tokens import agent_headers, headers

PAID = AIMessage(content="CLM-1008 is paid.")


def payments_made():
    with engine().connect() as conn:
        return conn.scalar(select(func.count()).select_from(payments))


def asks(claim_id="CLM-1008", n="1", said=""):
    reply = call("sign_off_claim", {"claim_id": claim_id}, n)
    return reply.model_copy(update={"content": said})


def both():
    calls = [asks(), asks("CLM-1003", "2")]
    return AIMessage(content="", tool_calls=[c.tool_calls[0] for c in calls])


def decided_again(claim_id, payout):
    """Send a held decision back, and have it decided again."""
    agents = TestClient(app, headers=headers() | agent_headers())
    agents.post(f"/api/claims/{claim_id}/send-back", json={"note": "Look again."})
    agents.post(f"/api/claims/{claim_id}/take", json={"taken_by": "dispatch"})
    found = records.decide(agents, claim_id, payout=payout)
    assert found.json()["status"] == "awaiting_signoff", found.json()


def test_a_sign_off_waits_with_a_card_from_our_records(dana, monkeypatch):
    claim = held()
    scripted(monkeypatch, asks(said="I'll pay Toto $9,999.00 for CLM-1001."))
    _, turn = asked(dana, "Sign off CLM-1008.")
    customer = dana.get(f"/api/customers/{claim['customer_id']}").json()["name"]
    assert turn["status"] == "waiting"
    (step,) = turn["steps"]
    assert step["status"] == "waiting"
    assert turn["confirmation"] == {
        "step_id": step["step_id"],
        "claim_id": "CLM-1008",
        "customer": customer,
        "amount": 2240.0,
        "reason": claim["decision"]["reason"],
    }
    assert payments_made() == 0


def test_a_confirmed_sign_off_pays_once_on_a_fresh_copilot(dana, monkeypatch):
    held()
    scripted(monkeypatch, call("get_queue", n="0"), asks())
    conversation_id, _ = asked(dana, "Sign off CLM-1008.")
    seen = []
    model = scripted(
        monkeypatch, lambda messages: seen.extend(tool_answers(messages)) or PAID
    )
    turn = answered(dana, conversation_id)
    assert (turn["status"], turn["answer"]) == ("done", "CLM-1008 is paid.")
    assert next(model.replies, None) is None
    assert [s["tool"] for s in turn["steps"]] == ["get_queue", "sign_off_claim"]
    assert turn["steps"][1]["status"] == "done"
    assert seen[1] == "Signed off. CLM-1008 was paid $2,240.00."
    assert turn["model_calls"] == 3
    claim = dana.get("/api/claims/CLM-1008").json()
    assert claim["payment"]["paid_by"] == "Dana Whitfield"
    assert payments_made() == 1


def test_cancel_pays_nothing_and_the_model_is_told(dana, monkeypatch):
    held()
    scripted(monkeypatch, asks())
    conversation_id, _ = asked(dana, "Sign off CLM-1008.")
    seen = []
    scripted(
        monkeypatch,
        lambda messages: (
            seen.extend(tool_answers(messages)) or AIMessage(content="Canceled.")
        ),
    )
    turn = answered(dana, conversation_id, confirmed=False)
    assert turn["status"] == "done"
    assert turn["steps"][0]["status"] == "refused"
    assert turn["steps"][0]["result"] == "Canceled. Nothing was paid."
    assert seen[0].startswith("The handler canceled, so nothing was signed off")
    assert payments_made() == 0
    assert dana.get("/api/claims/CLM-1008").json()["status"] == "awaiting_signoff"


def test_a_handler_who_cant_sign_off_gets_no_card(marcus, monkeypatch):
    held()
    seen = []
    scripted(
        monkeypatch,
        asks(),
        lambda messages: (
            seen.extend(tool_answers(messages)) or AIMessage(content="You can't.")
        ),
    )
    _, turn = asked(marcus, "Sign off CLM-1008.")
    assert (turn["status"], turn["confirmation"]) == ("done", None)
    assert turn["steps"][0]["status"] == "refused"
    assert seen == [marcus.get("/api/me").json()["approval_refused"]]
    assert payments_made() == 0


def test_two_sign_offs_in_one_step_give_two_cards_in_turn(dana, monkeypatch):
    held()
    held("CLM-1003", 1800.0)
    scripted(monkeypatch, both(), PAID)
    conversation_id, turn = asked(dana, "Sign off both.")
    assert turn["confirmation"]["claim_id"] == "CLM-1008"
    turn = answered(dana, conversation_id)
    assert (turn["status"], turn["confirmation"]["claim_id"]) == ("waiting", "CLM-1003")
    assert payments_made() == 1
    turn = answered(dana, conversation_id, confirmed=False)
    assert turn["status"] == "done"
    assert {s["input"]: s["status"] for s in turn["steps"]} == {
        "CLM-1008": "done",
        "CLM-1003": "refused",
    }
    assert payments_made() == 1


@pytest.mark.parametrize("payout", [2240.0, 1500.0])
def test_a_claim_decided_again_while_its_card_waits_isnt_paid(
    dana, monkeypatch, payout
):
    held()
    scripted(monkeypatch, asks(), PAID)
    conversation_id, _ = asked(dana, "Sign off CLM-1008.")
    monkeypatch.setattr(
        "backend.routers.decisions.now", lambda: "2027-01-01T00:00:00+00:00"
    )
    decided_again("CLM-1008", payout)
    turn = answered(dana, conversation_id)
    (step,) = turn["steps"]
    assert step["status"] == "refused"
    assert step["result"] == (
        "CLM-1008 was decided again while the confirmation waited, and is now held at "
        f"${payout:,.2f}, so nothing was paid"
    )
    assert payments_made() == 0


def test_a_claim_signed_off_elsewhere_isnt_paid_again(dana, monkeypatch):
    held()
    scripted(monkeypatch, asks(), PAID)
    conversation_id, _ = asked(dana, "Sign off CLM-1008.")
    dana.post("/api/claims/CLM-1008/sign-off")
    turn = answered(dana, conversation_id)
    (step,) = turn["steps"]
    assert step["status"] == "refused"
    assert step["result"] == "CLM-1008 isn't waiting for a sign-off: it's decided"
    assert payments_made() == 1


def test_a_card_a_failed_turn_left_waiting_is_never_asked_again(dana, monkeypatch):
    held()
    held("CLM-1003", 1800.0)
    scripted(monkeypatch, both())
    conversation_id, _ = asked(dana, "Sign off both.")
    with monkeypatch.context() as broken:
        broken.setattr(api, "pause_turn", lambda *args: 1 / 0)
        turn = answered(dana, conversation_id, confirmed=False)
    assert turn["status"] == "failed"
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(tool_answers(messages)) or PAID)
    _, turn = asked(dana, "What now?", conversation_id)
    assert (turn["status"], turn["steps"]) == ("done", [])
    assert seen[0].startswith("The handler canceled")
    assert seen[1] == CUT_SHORT
    assert payments_made() == 0
