"""The improver's calls to the backend: its rounds, the results it reads and the
versions it saves. Only the improver uses this client, so the claim agent's
client still has no way to the scores or the handlers' decisions."""

from typing import Any

from agent.api import request


def create_round(handler_id: str) -> dict[str, Any]:
    return request("POST", "/rounds", json={"started_by": handler_id})


def round_record(round_id: int) -> dict[str, Any]:
    return request("GET", f"/rounds/{round_id}")


def record_stage(round_id: int, stage: str, progress: int) -> None:
    request(
        "POST",
        f"/rounds/{round_id}/stage",
        json={"stage": stage, "progress": progress},
    )


def record_proposal(round_id: int, proposal: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/rounds/{round_id}/proposal", json=proposal)


def record_decision(round_id: int, decision: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/rounds/{round_id}/decisions", json=decision)


def save_version(round_id: int, version: dict[str, Any]) -> dict[str, int]:
    return request("POST", f"/rounds/{round_id}/versions", json=version)


def save_recipe(round_id: int, recipe: dict[str, Any]) -> dict[str, int]:
    return request("POST", f"/rounds/{round_id}/recipes", json=recipe)


def recipe(version: int) -> dict[str, Any]:
    return request("GET", f"/recipes/{version}")


def create_evaluation(round_id: int, start: dict[str, Any]) -> dict[str, Any]:
    return request("POST", f"/rounds/{round_id}/evaluations", json=start)


def record_verdict(round_id: int) -> dict[str, Any]:
    return request("POST", f"/rounds/{round_id}/verdict")


def record_model_call(round_id: int, call: dict[str, Any]) -> None:
    request("POST", f"/rounds/{round_id}/model-calls", json=call)


def results(round_id: int) -> dict[str, Any]:
    return request("GET", f"/rounds/{round_id}/results")


def spending(round_id: int) -> dict[str, Any]:
    return request("GET", f"/rounds/{round_id}/spending")


def finish_round(round_id: int) -> dict[str, Any]:
    return request("POST", f"/rounds/{round_id}/finish")


def stop_working_rounds() -> dict[str, int]:
    return request("POST", "/rounds/stop-working")
