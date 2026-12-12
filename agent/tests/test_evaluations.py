"""Evaluations: copies of a labelled set worked through the same dispatcher and
claim agent as a dispatch, and kept apart from the queue."""

import threading

from fastapi.testclient import TestClient

from agent import api, dispatcher, harness, service
from agent.graph import claim_graph
from agent.tests.stubs import approval, claim, declines, on_model, stub

SETTINGS = {"model": "stub", "reasoning_effort": "none"}


def new_evaluation(eval_set="evaluation", tiny=False, concurrency=25):
    return api.create_evaluation(
        {**SETTINGS, "concurrency": concurrency, "eval_set": eval_set, "tiny": tiny}
    )


def test_an_evaluation_leaves_the_queue_as_it_was(monkeypatch):
    on_model(monkeypatch, declines)
    before = api.claims()
    run = new_evaluation()
    finished = dispatcher.dispatch(run)
    assert api.claims() == before
    assert finished["status"] == "finished"
    assert finished["summary"]["declined"] == 25
    ids = [c["claim_id"] for c in finished["claims"]]
    assert ids[0] == f"E{run['run_id']}-CLM-1001"
    assert len(set(ids)) == 25
    copy = claim(ids[0])
    assert copy["claim_id"] == ids[0]
    assert copy["evaluation_id"] == run["run_id"]
    assert copy["status"] == "decided"


def test_an_approval_held_for_sign_off_counts_as_finished(monkeypatch):
    on_model(monkeypatch, lambda: stub(*approval(1250)))
    run = new_evaluation("held_out", tiny=True, concurrency=5)
    finished = dispatcher.dispatch(run)
    held = claim(finished["claims"][0]["claim_id"])
    assert held["status"] == "awaiting_signoff"
    assert finished["status"] == "finished"
    assert finished["summary"]["in_progress"] == []
    assert len(finished["summary"]["awaiting_signoff"]) == 5
    state = claim_graph(stub(), "").get_state(harness.thread_config(held["thread_id"]))
    assert state.values["status"] == "awaiting_signoff"
    assert not state.interrupts
    assert not state.next
    scored = api.request("GET", f"/evaluations/{run['run_id']}")
    assert scored["measures"]["accuracy"] is not None

    later = api.create_dispatch({**SETTINGS, "concurrency": 3})
    assert held["claim_id"] not in [c["claim_id"] for c in later["claims"]]


def test_the_service_runs_an_evaluation_and_refuses_a_dispatch_meanwhile(
    monkeypatch,
):
    release = threading.Event()
    models = iter(range(100))

    def slow_declines():
        if next(models) == 0:
            release.wait(5)
        return declines()

    on_model(monkeypatch, slow_declines)
    monkeypatch.setattr(service, "start_up", lambda: None)
    with TestClient(service.app) as client:
        body = {"concurrency": 5, "eval_set": "held_out", "tiny": True}
        assert client.post("/evaluations", json=body).status_code == 202
        refused = client.post("/dispatches", json={"concurrency": 3})
        assert refused.status_code == 409
        release.set()
    evaluations = api.request("GET", "/evaluations")
    assert len(evaluations) == 1
    scored = api.request("GET", f"/evaluations/{evaluations[0]['run_id']}")
    assert scored["status"] == "finished"
    assert scored["concurrency"] == 5
    assert [c["copy_of"] for c in scored["claims"]] == [
        "CLM-1104",
        "CLM-1106",
        "CLM-1110",
        "CLM-1112",
        "CLM-1114",
    ]
    assert {c["status"] for c in scored["claims"]} == {"decided"}
    assert api.request("GET", "/dispatches/latest") is None
