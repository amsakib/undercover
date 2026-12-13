"""The claim agent's tools through the Gateway, and directly when there is none."""

import asyncio
import threading
from datetime import UTC, datetime

import pytest
from langchain_core.messages import ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from agent import api, check, context_tools, direct, harness, mcp_calls, tools
from agent import gateway as gateway_route
from agent.api import backend as real_backend
from agent.graph import claim_graph
from agent.harness import thread_config
from agent.tests.conftest import REGION
from agent.tests.stubs import (
    approval,
    call,
    claim,
    context,
    decision,
    resume,
    sign_off,
    steps,
    stub,
    work,
)
from agent.tests.test_tools import invoke

LINES = [
    {
        "description": "Hotel",
        "amount": 120,
        "quantity": 1,
        "kind": "expense",
        "nights": 0,
        "hours": 0,
    }
]


def every_tool():
    """A model that calls each of its tools once, then approves $120."""
    return stub(
        call("get_claim", {}, "1"),
        call("get_policy", {}, "2"),
        call("get_claim_history", {}, "3"),
        call("lookup_term", {"term": "unattended"}, "4"),
        call("get_plan", {"plan": "first"}, "5"),
        call("read_section", {"document": "claims_manual", "number": 9}, "6"),
        call("search_reference_data", {"query": "lisbon strike"}, "7"),
        call(
            "calculate_payout",
            {"benefit": "trip_delay", "lines": LINES, "paid_by_others": 0},
            "8",
        ),
        decision("approve", 120, "9"),
    )


def messages(claim_id):
    found = claim(claim_id)
    state = claim_graph(stub(), "").get_state(thread_config(found["thread_id"]))
    return [m for m in state.values["messages"] if isinstance(m, ToolMessage)]


def kinds(claim_id, kind):
    return [s["text"] for s in steps(claim_id) if s["kind"] == kind]


def test_each_tool_goes_through_the_gateway_signed_with_the_ids_filled_in(gateway):
    line = work("CLM-1001", every_tool())
    assert line == "CLM-1001 approve $120.00 decided"
    app, context_layer = "undercover-app___", "undercover-context___"
    assert gateway.names() == [
        app + "get_claim",
        app + "get_policy",
        app + "get_claim_history",
        context_layer + "lookup_term",
        context_layer + "get_plan",
        context_layer + "read_section",
        context_layer + "search_reference_data",
        app + "calculate_payout",
        app + "record_decision",
        app + "pay_claim",
    ]
    arguments = dict(gateway.calls)
    assert arguments[app + "get_claim"] == {"claim_id": "CLM-1001"}
    assert arguments[app + "get_policy"] == {"policy_id": "POL-2001"}
    assert arguments[app + "get_claim_history"] == {"customer_id": "CUS-3001"}
    assert arguments[app + "calculate_payout"]["claim_id"] == "CLM-1001"
    assert arguments[app + "pay_claim"] == {"claim_id": "CLM-1001", "amount": 120}
    assert claim("CLM-1001")["payment"]["amount"] == 120
    today = datetime.now(UTC).strftime("%Y%m%d")
    scope = f"Credential=testing/{today}/{REGION}/bedrock-agentcore/aws4_request"
    assert gateway.signatures
    for signature in gateway.signatures:
        assert signature.startswith(f"AWS4-HMAC-SHA256 {scope}")


def test_the_same_claim_is_decided_and_paid_directly(context_layer):
    assert work("CLM-1001", every_tool()) == "CLM-1001 approve $120.00 decided"
    assert claim("CLM-1001")["payment"]["amount"] == 120


def tool_calls(claim_id):
    return [s["text"].split()[0] for s in steps(claim_id) if s["kind"] == "tool_call"]


@pytest.mark.parametrize(
    ("route", "names"),
    [
        ("direct", ["get_claim", "lookup_term", "record_decision"]),
        (
            "gateway",
            [
                "undercover-app___get_claim",
                "undercover-context___lookup_term",
                "undercover-app___record_decision",
            ],
        ),
    ],
)
def test_tool_calls_are_named_as_the_route_names_them(route, names, request):
    request.getfixturevalue("gateway" if route == "gateway" else "context_layer")
    model = stub(
        call("get_claim"),
        call("lookup_term", {"term": "unattended"}, "2"),
        decision("decline", 0, "3"),
    )
    work("CLM-1001", model)
    assert tool_calls("CLM-1001") == names
    lookup = next(s for s in steps("CLM-1001") if s["kind"] == "lookup")
    assert lookup["detail"]["tool"] == names[1]


def test_the_model_sees_the_same_tools_without_the_ids_it_knows():
    schemas = {
        t.name: convert_to_openai_tool(t)["function"]["parameters"]
        for t in tools.CLAIM_TOOLS
    }
    for name in ("get_claim", "get_policy", "get_claim_history", "calculate_payout"):
        fields = set(schemas[name].get("properties", {}))
        assert not fields & {"claim_id", "policy_id", "customer_id"}, name
    assert "pay_claim" not in schemas


def test_both_routes_give_the_same_claim_text_that_the_check_screens(
    gateway, monkeypatch
):
    screened = []
    real_screen = check.screen

    def screen(text, record):
        screened.append(text)
        return real_screen(text, record)

    monkeypatch.setattr(check, "screen", screen)
    work("CLM-1001", stub(call("get_claim"), decision("decline", 0)))
    through_gateway = messages("CLM-1001")[0].text
    assert through_gateway == screened[0]
    directly = invoke(tools.get_claim, context("CLM-1001", "direct"))
    again = invoke(tools.get_claim, context("CLM-1001", "gateway"))
    assert directly == again == tools.claim_text(api.claim("CLM-1001"))


@pytest.mark.parametrize("route", ["direct", "gateway"])
def test_an_app_refusal_reaches_the_model_as_a_refusal(route, request):
    if route == "gateway":
        request.getfixturevalue("gateway")
    work("CLM-1001", stub(decision("decline", 50), decision("decline", 0, "3")))
    refused = messages("CLM-1001")[0]
    assert refused.status == "error"
    assert "422" in refused.text
    assert "Claims manual section 14" in refused.text
    assert claim("CLM-1001")["status"] == "decided"


def test_a_gateway_refusal_is_recorded_as_the_gateways(gateway):
    gateway.denied.add("undercover-app___get_claim_history")
    work("CLM-1001", stub(call("get_claim_history"), decision("decline", 0, "2")))
    refused = messages("CLM-1001")[0]
    assert refused.status == "error"
    refusal = next(s for s in steps("CLM-1001") if s["kind"] == "refusal")
    assert refusal["text"].startswith(
        "undercover-app___get_claim_history: Refused by the Gateway: "
        "Tool Execution Denied"
    )
    assert refusal["detail"] == {"by": "the Gateway"}
    assert claim("CLM-1001")["status"] == "decided"


def raise_the_limit(amount):
    found = api.request("GET", "/settings")["settings"]
    api.request("POST", "/settings", json={**found, "approval_limit": amount})


def test_a_payment_the_gateway_refuses_waits_for_a_sign_off_that_pays_it(gateway):
    raise_the_limit(2000)
    line = work("CLM-1001", stub(*approval(1500)))
    assert line == "CLM-1001 approve $1,500.00 waiting for sign-off"
    held = claim("CLM-1001")
    assert held["status"] == "awaiting_signoff"
    assert held["decision"]["hold_reason"].startswith("Refused by the Gateway")
    assert held["payment"] is None
    assert kinds("CLM-1001", "message")[-1] == "Waiting for a handler's sign-off."
    sign_off("CLM-1001")
    assert harness.paused_work("CLM-1001", stub()).saved().interrupts
    assert resume("CLM-1001") == "CLM-1001 approve $1,500.00 decided"
    paid = claim("CLM-1001")["payment"]
    assert (paid["amount"], paid["paid_by"]) == (1500, "Dana Whitfield")
    assert gateway.names().count("undercover-app___pay_claim") == 1
    assert (
        kinds("CLM-1001", "message").count("Signed off and paid by the handler.") == 1
    )


def test_the_agents_own_records_go_to_the_app_directly(gateway):
    work("CLM-1001", every_tool())
    app = {n.split("___")[1] for n in gateway.names() if n.startswith("undercover-app")}
    assert app <= set(direct.APP_OPERATIONS)
    assert kinds("CLM-1001", "check")
    assert kinds("CLM-1001", "tool_call")


def test_settings_set_after_import_are_used(monkeypatch):
    monkeypatch.setenv("UNDERCOVER_GATEWAY_URL", "https://gateway.example/mcp")
    monkeypatch.setenv("UNDERCOVER_CONTEXT", "http://127.0.0.1:9/mcp")
    monkeypatch.setenv("UNDERCOVER_API", "https://app.example")
    assert gateway_route.url() == "https://gateway.example/mcp"
    assert context_tools.chosen_route() == "gateway"
    assert direct.context_url() == "http://127.0.0.1:9/mcp"
    real_backend.cache_clear()
    try:
        assert str(real_backend().base_url) == "https://app.example/api/"
    finally:
        real_backend.cache_clear()


def test_the_context_layer_directly_and_through_the_gateway(gateway):
    for route in (direct, gateway_route):
        found = route.call(mcp_calls.CONTEXT, "lookup_term", {"term": "unattended"})
        assert found["sections"] == [5]
        with pytest.raises(api.Refused, match="No section 99"):
            route.call(
                mcp_calls.CONTEXT,
                "read_section",
                {"document": "claims_manual", "number": 99},
            )
    assert "undercover-context___lookup_term" in gateway.names()


def test_an_mcp_call_leaves_the_threads_event_loop_alone(context_layer):
    found = []

    def on_a_thread_with_a_loop():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        direct.call(mcp_calls.CONTEXT, "lookup_term", {"term": "unattended"})
        policy = asyncio.get_event_loop_policy()
        found.append(policy.get_event_loop() is loop and not loop.is_closed())
        loop.close()

    thread = threading.Thread(target=on_a_thread_with_a_loop)
    thread.start()
    thread.join()
    assert found == [True]
    direct.call(mcp_calls.CONTEXT, "lookup_term", {"term": "unattended"})
    assert asyncio.get_event_loop_policy().get_event_loop()
