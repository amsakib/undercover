"""Our agents' connection to the UnderCover backend at UNDERCOVER_API, and every
call the claim agent's side makes over it, each with the agent's key
(UNDERCOVER_API_KEY) in the X-API-Key header."""

import os
from functools import cache
from typing import Any

import httpx

BACKEND_URL = "http://127.0.0.1:8000"


@cache
def backend() -> httpx.Client:
    """The client for the backend, at UNDERCOVER_API when its first request is
    sent."""
    url = os.getenv("UNDERCOVER_API", BACKEND_URL)
    return httpx.Client(base_url=f"{url}/api", timeout=30)


class Refused(Exception):
    """The backend refused a request, such as a payment that waits for sign-off, with
    its reason alone for a person to read."""

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason or message


FAILED = (Refused, httpx.HTTPError)


def send(method: str, path: str, headers: dict[str, str], **kwargs: Any) -> Any:
    """Send one request with the headers that say who it's from, and return its JSON,
    or raise Refused with the reason."""
    response = backend().request(method, path, headers=headers, **kwargs)
    if response.is_error:
        try:
            reason = response.json()["detail"]
        except (ValueError, KeyError, TypeError):
            reason = response.text or response.reason_phrase
        raise Refused(f"Refused ({response.status_code}): {reason}", str(reason))
    return response.json()


def request(method: str, path: str, **kwargs: Any) -> Any:
    """Send one request with the agent's key."""
    key = os.environ.get("UNDERCOVER_API_KEY", "")
    return send(method, path, {"X-API-Key": key}, **kwargs)


def claims() -> list[dict[str, Any]]:
    return request("GET", "/claims")


def claim(claim_id: str) -> dict[str, Any]:
    return request("GET", f"/claims/{claim_id}")


def policy(policy_id: str) -> dict[str, Any]:
    return request("GET", f"/policies/{policy_id}")


def claim_history(customer_id: str) -> list[dict[str, Any]]:
    return request("GET", f"/customers/{customer_id}/claim-history")


def version(number: int) -> dict[str, Any]:
    return request("GET", f"/configuration/versions/{number}/agent")


def current_version() -> dict[str, Any]:
    return request("GET", "/configuration/current/agent")


def start_claim(claim_id: str, thread_id: str) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/start", json={"thread_id": thread_id})


def record_step(
    claim_id: str, kind: str, text: str, detail: dict[str, Any] | None
) -> None:
    request(
        "POST",
        f"/claims/{claim_id}/steps",
        json={"kind": kind, "text": text, "detail": detail},
    )


def record_model_call(claim_id: str, call: dict[str, Any]) -> None:
    request("POST", f"/claims/{claim_id}/model-calls", json=call)


def record_work_started(claim_id: str) -> None:
    request("POST", f"/claims/{claim_id}/work-started")


def record_work_period(claim_id: str, period: dict[str, Any]) -> None:
    request("POST", f"/claims/{claim_id}/work-periods", json=period)


def release(claim_id: str, reason: str) -> dict[str, Any]:
    return request(
        "POST",
        f"/claims/{claim_id}/release",
        json={"reason": reason},
    )


def take_claim(claim_id: str, taken_by: str) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/take", json={"taken_by": taken_by})


def record_claim_heartbeat(claim_id: str) -> None:
    request("POST", f"/claims/{claim_id}/heartbeat")


def stop_asked(claim_id: str) -> bool:
    return request("GET", f"/claims/{claim_id}/stop")["stop"]


def record_stopped(claim_id: str) -> None:
    request("POST", f"/claims/{claim_id}/stopped")


def calculate_payout(claim_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/payout", json=body)


def record_decision(claim_id: str, decision: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/decision", json=decision)


def pay(claim_id: str, amount: float) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/payments", json={"amount": amount})


def hold_for_sign_off(claim_id: str, reason: str) -> dict[str, Any]:
    return request("POST", f"/claims/{claim_id}/hold", json={"reason": reason})


def run(run_id: int) -> dict[str, Any]:
    return request("GET", f"/runs/{run_id}")


def finish_run(run_id: int) -> dict[str, Any]:
    return request("POST", f"/runs/{run_id}/finish")


def fail_run(run_id: int, reason: str) -> None:
    request("POST", f"/runs/{run_id}/fail", json={"reason": reason})


def record_run_heartbeat(run_id: int) -> None:
    request("POST", f"/runs/{run_id}/heartbeat")
