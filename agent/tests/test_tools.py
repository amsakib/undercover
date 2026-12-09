import httpx
import pytest
from langchain.tools import ToolRuntime

from agent import api, tools
from agent.tests.stubs import context, steps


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
    assert invoke(tools.get_policy, context())["policy_id"] == "POL-2001"
    history = invoke(tools.get_claim_history, context())
    assert history[0]["claim_id"] == "CLM-0412"


def test_lookup_tools(context_layer):
    found = invoke(tools.lookup_term, context(), term="unattended")
    assert found["sections"] == [5]
    fields = invoke(tools.describe_fields, context(), record="policy")
    assert fields["record"] == "policy"
    assert "per_item_limit" in invoke(tools.get_plan, context(), plan="first")
    assert invoke(tools.get_claim_rules, context())["rules"]
    facts = invoke(tools.search_reference_data, context(), query="lisbon strike")
    assert facts["facts"][0]["topic"] == "events"
    found = invoke(tools.search_documents, context(), query="wild animal")
    sections = [(s["document"], s["number"]) for s in found["sections"]]
    assert ("claims_manual", 7) in sections


def test_read_section_records_the_read(context_layer):
    section = invoke(tools.read_section, context(), document="claims_manual", number=10)
    assert section["title"] == "Meals without receipts"
    assert [s["text"] for s in steps("CLM-1001")] == [
        "Claims manual 10. Meals without receipts"
    ]


def test_a_refusal_is_raised(context_layer):
    with pytest.raises(api.Refused, match=r"No section 99"):
        invoke(tools.read_section, context(), document="claims_manual", number=99)


def test_an_error_without_json_keeps_its_status_and_text(monkeypatch):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(502, text="Bad gateway from a proxy")
    )
    client = httpx.Client(transport=transport, base_url="http://testserver")
    monkeypatch.setattr(api, "backend", lambda: client)
    with pytest.raises(api.Refused, match=r"Refused \(502\): Bad gateway"):
        api.claims()
