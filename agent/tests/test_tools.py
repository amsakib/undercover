import json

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


def looked_up(tool, **args):
    """A context tool's answer for the model, as JSON, and its artifact."""
    content, artifact = invoke(tool, context(), **args)
    return json.loads(content), artifact


def test_lookup_tools(context_layer):
    found, _ = looked_up(tools.lookup_term, term="unattended")
    assert found["sections"] == [5]
    fields, _ = looked_up(tools.describe_fields, record="policy")
    assert fields["record"] == "policy"
    assert "per_item_limit" in looked_up(tools.get_plan, plan="first")[0]
    assert looked_up(tools.get_claim_rules)[0]["rules"]
    facts, _ = looked_up(tools.search_reference_data, query="lisbon strike")
    assert facts["facts"][0]["topic"] == "events"
    found, _ = looked_up(tools.search_documents, query="wild animal")
    sections = [(s["document"], s["number"]) for s in found["sections"]]
    assert ("claims_manual", 7) in sections


def test_a_lookup_names_what_it_looked_up_and_where(context_layer):
    section, artifact = looked_up(
        tools.read_section, document="claims_manual", number=10
    )
    assert section["title"] == "Meals without receipts"
    assert artifact["lookup"] == "section"
    assert artifact["subject"] == "Claims manual 10. Meals without receipts"
    assert artifact["files"] == [
        {"file": "claims_manual.md", "source": section["source"]}
    ]
    assert steps("CLM-1001") == []


def test_a_document_search_names_each_file_once(context_layer):
    found, artifact = looked_up(tools.search_documents, query="deductible")
    files = [f["file"] for f in artifact["files"]]
    assert sorted(files) == ["claims_manual.md", "policy_wording.md"]
    assert len(found["sections"]) > len(files)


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
