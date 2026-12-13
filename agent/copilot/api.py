"""Every call the Copilot makes to the UnderCover backend, each with the sign-in of the
handler it's working for, so it sees and does exactly what they can. It never sends the
agent's key."""

from typing import Any

from pydantic import SecretStr

from agent import api


def request(sign_in: SecretStr, method: str, path: str, **kwargs: Any) -> Any:
    """Send one request with a handler's sign-in, or raise api.Refused."""
    headers = {"Authorization": f"Bearer {sign_in.get_secret_value()}"}
    return api.send(method, path, headers, **kwargs)


def signed_in(sign_in: SecretStr) -> dict[str, Any]:
    return request(sign_in, "GET", "/me")


def success_criteria(sign_in: SecretStr) -> dict[str, Any]:
    return request(sign_in, "GET", "/success-criteria")


def claims(sign_in: SecretStr) -> list[dict[str, Any]]:
    return request(sign_in, "GET", "/claims")


def claim(sign_in: SecretStr, claim_id: str) -> dict[str, Any]:
    return request(sign_in, "GET", f"/claims/{claim_id}")


def claim_steps(sign_in: SecretStr, claim_id: str) -> list[dict[str, Any]]:
    return request(sign_in, "GET", f"/claims/{claim_id}/steps")


def find_customers(sign_in: SecretStr, name: str) -> list[dict[str, Any]]:
    return request(sign_in, "GET", "/customers", params={"name": name})


def customer(sign_in: SecretStr, customer_id: str) -> dict[str, Any]:
    return request(sign_in, "GET", f"/customers/{customer_id}")


def policy(sign_in: SecretStr, policy_id: str) -> dict[str, Any]:
    return request(sign_in, "GET", f"/policies/{policy_id}")


def latest_dispatch(sign_in: SecretStr) -> dict[str, Any] | None:
    return request(sign_in, "GET", "/dispatches/latest")


def evaluations(sign_in: SecretStr) -> list[dict[str, Any]]:
    return request(sign_in, "GET", "/evaluations")


def run(sign_in: SecretStr, run_id: int) -> dict[str, Any]:
    return request(sign_in, "GET", f"/runs/{run_id}")


def settings(sign_in: SecretStr) -> dict[str, Any]:
    return request(sign_in, "GET", "/settings")["settings"]


def run_settings(sign_in: SecretStr) -> dict[str, int]:
    return request(sign_in, "GET", "/runs/settings")


def start_dispatch(
    sign_in: SecretStr, concurrency: int, max_claims: int
) -> dict[str, Any]:
    body = {"concurrency": concurrency, "max_claims": max_claims}
    return request(sign_in, "POST", "/dispatches/start", json=body)


def start_evaluation(sign_in: SecretStr, start: dict[str, Any]) -> dict[str, Any]:
    return request(sign_in, "POST", "/evaluations/start", json=start)


def send_back(sign_in: SecretStr, claim_id: str, note: str) -> dict[str, Any]:
    path = f"/claims/{claim_id}/send-back"
    return request(sign_in, "POST", path, json={"note": note})


def sign_off(sign_in: SecretStr, claim_id: str) -> dict[str, Any]:
    return request(sign_in, "POST", f"/claims/{claim_id}/sign-off")


def start_step(sign_in: SecretStr, turn_id: int, step: dict[str, Any]) -> int:
    return request(sign_in, "POST", f"/turns/{turn_id}/steps", json=step)["step_id"]


def end_step(
    sign_in: SecretStr, turn_id: int, step_id: int, end: dict[str, Any]
) -> None:
    request(sign_in, "POST", f"/turns/{turn_id}/steps/{step_id}/end", json=end)


def finish_turn(sign_in: SecretStr, turn_id: int, end: dict[str, Any]) -> None:
    request(sign_in, "POST", f"/turns/{turn_id}/finish", json=end)


def pause_turn(sign_in: SecretStr, turn_id: int, pause: dict[str, Any]) -> None:
    request(sign_in, "POST", f"/turns/{turn_id}/pause", json=pause)


def fail_turn(sign_in: SecretStr, turn_id: int, failure: dict[str, Any]) -> None:
    request(sign_in, "POST", f"/turns/{turn_id}/fail", json=failure)
