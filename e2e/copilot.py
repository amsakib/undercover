"""A stand-in for the Copilot for the end-to-end tests, on port 8007.

It accepts each turn as the Copilot does, then plays a script chosen by the message
through the backend with the handler's sign-in, slowly enough for the sidebar to show
each step. It calls no model.
"""

import re
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI

BACKEND = "http://127.0.0.1:8100/api"
PAUSE = 1.5
CLAIM = re.compile(r"CLM-\d+")
SPENT = {"model_calls": 2, "cost": 0.0042}
FILES = [
    {
        "file": "data/knowledge/glossary.json",
        "source": {
            "system": "Claims glossary",
            "owner": "Claims operations",
            "reviewed": "2026-05-12",
        },
    }
]
TABLE = """**{claim}** is held for a sign-off.

| Fact | Value |
|---|---|
| Claim | {claim} |
| Payout | {payout} |

- The payout is over the limit.
- See [our site](https://example.com/outside).

![a picture](https://example.com/picture.png)
"""

app = FastAPI(title="Copilot stand-in")
waiting: dict[int, dict[str, Any]] = {}


class Turn:
    """One turn, recorded with the backend as the handler who asked for it."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.turn_id = payload["turn_id"]
        headers = {"Authorization": f"Bearer {payload['sign_in']}"}
        self.app = httpx.Client(base_url=BACKEND, headers=headers, timeout=30)

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        response = self.app.post(f"/turns/{self.turn_id}{path}", json=body)
        return response.raise_for_status().json()

    def start(self, tool: str, kind: str, **arguments: Any) -> int:
        shown = " ".join(str(value) for value in arguments.values())
        step = {"tool": tool, "kind": kind, "input": shown, "arguments": arguments}
        return self.post("/steps", step)["step_id"]

    def end(self, step_id: int, status: str, result: str, **detail: Any) -> None:
        ended = {"status": status, "result": result, "detail": detail or None}
        self.post(f"/steps/{step_id}/end", ended)

    def call(self, step_id: int, response: httpx.Response) -> str:
        """End a step with what the backend said: done, or refused with the
        reason."""
        status = "refused" if response.is_error else "done"
        said = response.json()["detail"] if response.is_error else response.text
        self.end(step_id, status, said[:2000])
        return said

    def finish(self, answer: str) -> None:
        self.post("/finish", {"answer": answer, **SPENT})


def explain(turn: Turn, message: str) -> None:
    """A lookup of a claim, then of a term in the context layer, then an answer with a
    table, a list, a claim's id, an outside link and an image."""
    claim_id = CLAIM.findall(message)[0]
    step_id = turn.start("get_claim", "claims", claim_id=claim_id)
    time.sleep(PAUSE)
    turn.call(step_id, turn.app.get(f"/claims/{claim_id}"))
    time.sleep(PAUSE)
    step_id = turn.start("lookup_term", "context", term="unattended")
    time.sleep(PAUSE)
    turn.end(step_id, "done", "Left where nobody is watching it.", files=FILES)
    time.sleep(PAUSE)
    turn.finish(TABLE.format(claim=claim_id, payout="$1,250.00"))


def dispatch(turn: Turn, message: str) -> None:
    """An action: a dispatch, and what the backend said."""
    step_id = turn.start("start_dispatch", "action", claim_agents=10)
    time.sleep(PAUSE)
    started = turn.app.post("/dispatches/start", json={"concurrency": 10, "max_claims": None})
    said = turn.call(step_id, started)
    time.sleep(PAUSE)
    turn.finish(said if started.is_error else "The dispatch has started.")


def ask_to_sign_off(turn: Turn, message: str) -> None:
    """A sign-off that waits for the handler, with the card from the records."""
    claim_id = CLAIM.findall(message)[0]
    claim = turn.app.get(f"/claims/{claim_id}").json()
    customer = turn.app.get(f"/customers/{claim['customer_id']}").json()
    step_id = turn.start("sign_off_claim", "action", claim_id=claim_id)
    card = {
        "claim_id": claim_id,
        "customer": customer["name"],
        "amount": claim["decision"]["payout"],
        "reason": claim["decision"]["reason"],
    }
    waiting[turn.turn_id] = {"step_id": step_id, "claim_id": claim_id}
    turn.post("/pause", {"step_id": step_id, "card": card, **SPENT})


def sign_off(turn: Turn, confirmed: bool) -> None:
    """The turn after its card is answered."""
    asked = waiting.pop(turn.turn_id)
    if confirmed:
        paid = turn.app.post(f"/claims/{asked['claim_id']}/sign-off")
        turn.call(asked["step_id"], paid)
        turn.finish(f"{asked['claim_id']} is signed off and paid.")
    else:
        turn.end(asked["step_id"], "refused", "Canceled. Nothing was paid.")
        turn.finish("I haven't signed it off. What would you like instead?")


def greet(turn: Turn, message: str) -> None:
    turn.finish(f"You said: {message}")


def script(message: str) -> Callable[[Turn, str], None]:
    """The script a message asks for."""
    if message.startswith("Why does"):
        return explain
    if message.startswith("Start a dispatch"):
        return dispatch
    if message.startswith("Sign off"):
        return ask_to_sign_off
    return greet


@app.get("/ping", operation_id="ping")
def ping() -> dict[str, str]:
    """Check that the stand-in is running."""
    return {"status": "Healthy"}


@app.post("/invocations", operation_id="invoke")
def invoke(payload: dict[str, Any]) -> dict[str, bool]:
    """Accept a turn, or the answer to a confirmation, and play it."""
    turn = Turn(payload)
    if payload["operation"] == "work_turn":
        play, asked = script(payload["message"]), payload["message"]
        threading.Thread(target=play, args=(turn, asked)).start()
    else:
        confirmed = payload["confirmed"]
        threading.Thread(target=sign_off, args=(turn, confirmed)).start()
    return {"accepted": True}


uvicorn.run(app, port=8007)
