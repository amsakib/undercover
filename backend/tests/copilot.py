"""The Copilot's side for the backend's tests: what it was sent, and a conversation
played out through the API as each handler."""

from fastapi.testclient import TestClient

from backend import agent_transport
from backend.main import app
from backend.tests.tokens import DANA, MARCUS, headers

CARD = {
    "claim_id": "CLM-1008",
    "customer": "Lena Hoffmann",
    "amount": 2240.0,
    "reason": "The hospital stay is covered.",
}
SPENT = {"model_calls": 2, "cost": 0.004}


class Copilot:
    """Stands in for the Copilot behind the transport."""

    def __init__(self, monkeypatch):
        self.sent = []
        self.error = None
        monkeypatch.setattr(agent_transport, "send_to_copilot", self.take)

    def take(self, payload, conversation_id):
        self.sent.append((payload, conversation_id))
        if self.error:
            raise self.error


def as_dana():
    return TestClient(app, headers=headers(DANA))


def as_marcus():
    return TestClient(app, headers=headers(MARCUS))


def ask(handler, message="What needs me today?", conversation_id=None):
    """Send a message, in a new conversation or one there is."""
    path = f"/{conversation_id}/messages" if conversation_id else "/start"
    return handler.post(f"/api/conversations{path}", json={"message": message})


def started(handler, message="What needs me today?"):
    """A new conversation, with its turn's id."""
    answer = ask(handler, message)
    assert answer.status_code == 202, answer.json()
    return answer.json()["conversation_id"], answer.json()["turn_id"]


def step(handler, turn_id, tool="get_claim", kind="claims", **values):
    body = {"tool": tool, "kind": kind, "input": "CLM-1008", "arguments": {}} | values
    return handler.post(f"/api/turns/{turn_id}/steps", json=body)


def finish(handler, turn_id, answer="Nothing does."):
    return handler.post(f"/api/turns/{turn_id}/finish", json={"answer": answer} | SPENT)


def paused(handler, turn_id):
    """Pause a turn for a sign-off, and return its step's id."""
    step_id = step(handler, turn_id, "sign_off_claim", "action").json()["step_id"]
    body = {"step_id": step_id, "card": CARD} | SPENT
    answer = handler.post(f"/api/turns/{turn_id}/pause", json=body)
    assert answer.status_code == 200, answer.json()
    return step_id


def answer(handler, conversation_id, step_id, confirmed=True):
    return handler.post(
        f"/api/conversations/{conversation_id}/confirmation",
        json={"step_id": step_id, "confirmed": confirmed},
    )


def turns_of(handler, conversation_id):
    return handler.get(f"/api/conversations/{conversation_id}").json()["turns"]
