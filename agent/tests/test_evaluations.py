"""Evaluations: copies of a labelled set worked through the same dispatcher and
claim agent as a dispatch, and kept apart from the queue."""

from agent import api, dispatcher, harness
from agent.graph import claim_graph
from agent.tests.serving import ask, work_ended
from agent.tests.stubs import approval, claim, declines, new_dispatch, on_model, stub
from backend.tests.records import new_evaluation


def test_an_evaluation_leaves_the_queue_as_it_was(monkeypatch):
    on_model(monkeypatch, declines)
    before = api.claims()
    run = new_evaluation("evaluation", tiny=False, concurrency=25)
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
    run = new_evaluation()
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

    later = new_dispatch()
    assert held["claim_id"] not in [c["claim_id"] for c in later["claims"]]


def test_the_agent_works_an_evaluation_the_app_created(monkeypatch):
    on_model(monkeypatch, declines)
    run_id = new_evaluation()["run_id"]
    assert ask("work_run", run_id=run_id) == {"accepted": True}
    work_ended()
    scored = api.request("GET", f"/evaluations/{run_id}")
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
