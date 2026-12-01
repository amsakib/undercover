import httpx
import pytest
from langchain.tools import ToolRuntime

from agent import api, tools
from agent.tests.stubs import steps


def runtime(context):
    return ToolRuntime(
        state={},
        context=context,
        config={},
        stream_writer=lambda _: None,
        tool_call_id="1",
        store=None,
    )


def invoke(tool, context=None, **args):
    if context is not None:
        args["runtime"] = runtime(context)
    return tool.func(**args)


def test_read_tools():
    assert invoke(tools.get_policy, policy_id="POL-2001")["policy_id"] == "POL-2001"
    history = invoke(tools.get_claim_history, customer_id="CUS-3001")
    assert history[0]["claim_id"] == "CLM-0412"
    assert "per_item_limit" in invoke(tools.get_plan, plan="first")


def test_lookup_tools():
    contents = invoke(tools.get_contents, document="manual")
    assert "Repeat claims" in [s["title"] for s in contents["sections"]]
    found = invoke(tools.search_documents, query="wild animal")
    assert ("manual", "7") in [(s["document"], s["section"]) for s in found]


def test_get_section_records_the_read():
    context = tools.ClaimContext("CLM-1001", None)
    section = invoke(tools.get_section, context, document="manual", section="10")
    assert section["title"] == "Meals without receipts"
    assert [s["text"] for s in steps("CLM-1001")] == [
        "Claims manual 10. Meals without receipts"
    ]


def test_a_refusal_is_raised():
    with pytest.raises(api.Refused, match=r"Refused \(404\)"):
        invoke(tools.get_policy, policy_id="POL-0000")


def test_an_error_without_json_keeps_its_status_and_text(monkeypatch):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(502, text="Bad gateway from a proxy")
    )
    monkeypatch.setattr(
        api, "client", httpx.Client(transport=transport, base_url="http://testserver")
    )
    with pytest.raises(api.Refused, match=r"Refused \(502\): Bad gateway"):
        api.claims()
