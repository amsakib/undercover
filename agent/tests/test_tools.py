import json
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from langchain.tools import ToolRuntime
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

from agent import api, context_tools, tools
from agent.context_tools import ToolContext
from agent.tests.stubs import call, context, steps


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
    found, _ = looked_up(context_tools.lookup_term, term="unattended")
    assert found["sections"] == [5]
    fields, _ = looked_up(context_tools.describe_fields, record="policy")
    assert fields["record"] == "policy"
    assert "per_item_limit" in looked_up(context_tools.get_plan, plan="first")[0]
    assert looked_up(context_tools.get_claim_rules)[0]["rules"]
    facts, _ = looked_up(context_tools.search_reference_data, query="lisbon strike")
    assert facts["facts"][0]["topic"] == "events"
    found, _ = looked_up(context_tools.search_documents, query="wild animal")
    sections = [(s["document"], s["number"]) for s in found["sections"]]
    assert ("claims_manual", 7) in sections


@dataclass
class OtherContext(ToolContext):
    """A context of another agent's, which has no claim."""

    name: str


@pytest.mark.parametrize("route", ["direct", "gateway"])
def test_a_context_tool_works_for_each_agents_context(route, gateway):
    """Called as a graph's ToolNode calls it, which checks the context's type."""
    node = ToolNode([context_tools.lookup_term])
    for its_own in (context(route=route), OtherContext(route=route, name="another")):
        builder = StateGraph(MessagesState, context_schema=type(its_own))
        builder.add_node("tools", node)
        builder.add_edge(START, "tools")
        asked: Any = {"messages": [call("lookup_term", {"term": "unattended"})]}
        answered = builder.compile().invoke(asked, context=its_own)["messages"][-1]
        assert answered.status == "success", answered.text
        assert json.loads(answered.text)["sections"] == [5]
    through_the_gateway = ["undercover-context___lookup_term"] * 2
    assert gateway.names() == (through_the_gateway if route == "gateway" else [])


def test_a_lookup_names_what_it_looked_up_and_where(context_layer):
    section, artifact = looked_up(
        context_tools.read_section, document="claims_manual", number=10
    )
    assert section["title"] == "Meals without receipts"
    assert artifact["lookup"] == "section"
    assert artifact["subject"] == "Claims manual 10. Meals without receipts"
    assert artifact["files"] == [
        {"file": "claims_manual.md", "source": section["source"]}
    ]
    assert steps("CLM-1001") == []


def test_a_document_search_names_each_file_once(context_layer):
    found, artifact = looked_up(context_tools.search_documents, query="deductible")
    files = [f["file"] for f in artifact["files"]]
    assert sorted(files) == ["claims_manual.md", "policy_wording.md"]
    assert len(found["sections"]) > len(files)


def test_a_refusal_is_raised(context_layer):
    with pytest.raises(api.Refused, match=r"No section 99"):
        invoke(
            context_tools.read_section, context(), document="claims_manual", number=99
        )


def test_an_error_without_json_keeps_its_status_and_text(monkeypatch):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(502, text="Bad gateway from a proxy")
    )
    client = httpx.Client(transport=transport, base_url="http://testserver")
    monkeypatch.setattr(api, "backend", lambda: client)
    with pytest.raises(api.Refused, match=r"Refused \(502\): Bad gateway"):
        api.claims()
