"""Every call the agent makes to the UnderCover backend at UNDERCOVER_API, each
with the agent's key (UNDERCOVER_API_KEY) in the X-API-Key header."""

import os
from functools import cache
from typing import Any, Literal

import httpx

BACKEND_URL = "http://127.0.0.1:8000"

Document = Literal["wording", "manual"]


@cache
def backend() -> httpx.Client:
    """The client for the backend, at UNDERCOVER_API when its first request is
    sent."""
    url = os.getenv("UNDERCOVER_API", BACKEND_URL)
    return httpx.Client(base_url=f"{url}/api", timeout=30)


class Refused(Exception):
    """The backend refused a request, such as a payment that waits for sign-off."""


def request(method: str, path: str, **kwargs: Any) -> Any:
    """Send one request and return its JSON, or raise Refused with the reason."""
    headers = {"X-API-Key": os.environ.get("UNDERCOVER_API_KEY", "")}
    response = backend().request(method, path, headers=headers, **kwargs)
    if response.is_error:
        try:
            reason = response.json()["detail"]
        except (ValueError, KeyError, TypeError):
            reason = response.text or response.reason_phrase
        raise Refused(f"Refused ({response.status_code}): {reason}")
    return response.json()


def backend_up() -> bool:
    """Whether the backend answers."""
    try:
        backend().get("/health")
    except httpx.TransportError:
        return False
    return True


def claims() -> list[dict[str, Any]]:
    return request("GET", "/claims")


def claim(claim_id: str) -> dict[str, Any]:
    return request("GET", f"/claims/{claim_id}")


def policy(policy_id: str) -> dict[str, Any]:
    return request("GET", f"/policies/{policy_id}")


def claim_history(customer_id: str) -> list[dict[str, Any]]:
    return request("GET", f"/customers/{customer_id}/claim-history")


def plan(name: str) -> dict[str, Any]:
    return request("GET", f"/plans/{name}")


def contents(document: Document) -> dict[str, Any]:
    return request("GET", f"/documents/{document}")


def section(document: Document, number: str) -> dict[str, str]:
    return request("GET", f"/documents/{document}/sections/{number}")


def search(query: str) -> list[dict[str, str]]:
    return request("GET", "/documents/search", params={"query": query})


def version(number: int) -> dict[str, Any]:
    return request("GET", f"/configuration/versions/{number}/agent")


def current_version() -> dict[str, Any]:
    return request("GET", "/configuration/current/agent")


def start_claim(claim_id: str, thread_id: str) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/start", json={"thread_id": thread_id})


def record_step(claim_id: str, kind: str, text: str) -> None:
    request("POST", f"/claims/{claim_id}/steps", json={"kind": kind, "text": text})


def record_model_call(claim_id: str, call: dict[str, Any]) -> None:
    request("POST", f"/claims/{claim_id}/model-calls", json=call)


def record_work_period(claim_id: str, period: dict[str, Any]) -> None:
    request("POST", f"/claims/{claim_id}/work-periods", json=period)


def release(claim_id: str, reason: str) -> dict[str, Any]:
    return request(
        "POST",
        f"/claims/{claim_id}/release",
        json={"reason": reason},
    )


def calculate_payout(claim_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/payout", json=body)


def record_decision(claim_id: str, decision: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/decision", json=decision)


def pay(claim_id: str, amount: float) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/payments", json={"amount": amount})


def hold_for_sign_off(claim_id: str, reason: str) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/hold", json={"reason": reason})


def create_dispatch(settings: dict[str, Any]) -> dict[str, Any]:
    return request("POST", "/dispatches", json=settings)


def create_evaluation(settings: dict[str, Any]) -> dict[str, Any]:
    return request("POST", "/evaluations", json=settings)


def run(run_id: int) -> dict[str, Any]:
    return request("GET", f"/runs/{run_id}")


def finish_run(run_id: int) -> dict[str, Any]:
    return request("POST", f"/runs/{run_id}/finish")


def stop_runs() -> dict[str, int]:
    return request("POST", "/runs/stop")
