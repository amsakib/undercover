"""The context layer's tools, on data governance's own files."""

import ast
import asyncio
import json
from pathlib import Path

import pytest

from context import files, server

CONTEXT = Path(__file__).parent.parent
SOURCE_KEYS = {"system", "owner", "reviewed"}
MCP_HEADERS = {
    "host": "abc123.lambda-url.eu-west-2.on.aws",
    "content-type": "application/json",
    "accept": "application/json, text/event-stream",
}


def run(coroutine):
    """Run a coroutine on a loop of its own, leaving the thread's loop alone."""
    with asyncio.Runner(loop_factory=asyncio.new_event_loop) as runner:
        return runner.run(coroutine)


def every_answer():
    return [
        server.lookup_term("unattended"),
        server.lookup_term("zeppelin"),
        server.describe_fields("previous_claim"),
        server.get_plan("first"),
        server.get_claim_rules(),
        server.search_reference_data("lisbon strike"),
        server.read_section("policy_wording", 5),
    ]


def test_lookup_term():
    found = server.lookup_term("UNATTENDED")
    assert found["term"] == "Unattended"
    assert found["definition"].startswith("Out of your sight")
    assert found["sections"] == [5]
    unknown = server.lookup_term("zeppelin")
    assert unknown["unknown_term"] == "zeppelin"
    assert "Unattended" in unknown["terms"]


def test_describe_fields():
    found = server.describe_fields("previous_claim")
    assert found["record"] == "previous_claim"
    assert found["fields"]


def test_get_plan():
    found = server.get_plan("first")
    assert found["plan"] == "first"
    assert found["deductible"] == 0
    assert found["deductible_applies_to"] == ["baggage", "emergency_medical"]
    assert [a["add_on"] for a in found["add_ons"]] == [
        "adventure_sports",
        "pre_existing_waiver",
        "electronics_plus",
    ]


def test_get_claim_rules():
    rules = server.get_claim_rules()["rules"]
    assert "repeat_claims" in [r["rule"] for r in rules]


def test_search_reference_data():
    found = server.search_reference_data("lisbon STRIKE")["facts"]
    assert len(found) == 1
    assert found[0]["topic"] == "events"
    assert found[0]["fact"].startswith("Lisbon, June 20, 2026")
    assert server.search_reference_data("zeppelin")["facts"] == []


def test_search_documents():
    found = server.search_documents("wild animal")["sections"]
    assert ("claims_manual", 7) in [(s["document"], s["number"]) for s in found]
    for section in found:
        assert section["file"] == f"{section['document']}.md"
        assert set(section["source"]) == SOURCE_KEYS


def test_read_section():
    found = server.read_section("claims_manual", 14)
    assert found["title"] == "Records"
    assert found["version"] == "2026.2"
    assert found["text"].startswith("Every decision record holds")
    with pytest.raises(server.ToolError, match="No section 99 in claims_manual"):
        server.read_section("claims_manual", 99)


def test_every_answer_names_its_file_and_its_source():
    for answer in every_answer():
        assert (CONTEXT / answer["file"]).exists()
        assert set(answer["source"]) == SOURCE_KEYS


def test_no_section_holds_front_matter():
    for document in files.DOCUMENTS.values():
        for section in document.sections.values():
            assert "reviewed:" not in section.text
            assert "version:" not in section.text
    assert files.DOCUMENTS["policy_wording"].version == "2026.1"


def test_the_files_are_read_once_at_import(monkeypatch):
    def no_reading(*args, **kwargs):
        raise AssertionError("a file was read for a request")

    monkeypatch.setattr(Path, "read_text", no_reading)
    monkeypatch.setattr(Path, "open", no_reading)
    assert every_answer()
    assert server.search_documents("receipts")["sections"]


def test_every_tool_is_read_only_described_in_a_line_with_no_optional_inputs():
    tools = run(server.build_server().list_tools())
    assert [t.name for t in tools] == [t.__name__ for t in server.TOOLS]
    for tool in tools:
        assert tool.annotations, tool.name
        assert tool.annotations.readOnlyHint, tool.name
        assert tool.description, tool.name
        assert "\n" not in tool.description, tool.name
        properties = set(tool.inputSchema.get("properties", {}))
        assert properties == set(tool.inputSchema.get("required", [])), tool.name


def function_url_event(body):
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/mcp",
        "rawQueryString": "",
        "headers": MCP_HEADERS,
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "abc123",
            "domainName": MCP_HEADERS["host"],
            "domainPrefix": "abc123",
            "http": {
                "method": "POST",
                "path": "/mcp",
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.1",
                "userAgent": "test",
            },
            "requestId": "request-1",
            "routeKey": "$default",
            "stage": "$default",
            "time": "10/Dec/2026:00:00:00 +0000",
            "timeEpoch": 0,
        },
        "body": json.dumps(body),
        "isBase64Encoded": False,
    }


def test_the_lambda_handler_answers_function_url_requests_twice():
    listed = server.handler(
        function_url_event({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
        None,
    )
    assert listed["statusCode"] == 200
    names = [t["name"] for t in json.loads(listed["body"])["result"]["tools"]]
    assert len(names) == len(server.TOOLS)
    called = server.handler(
        function_url_event(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "lookup_term", "arguments": {"term": "unattended"}},
            }
        ),
        None,
    )
    assert called["statusCode"] == 200
    result = json.loads(called["body"])["result"]
    assert not result["isError"]
    assert json.loads(result["content"][0]["text"])["term"] == "Unattended"


def test_the_context_layer_imports_nothing_from_the_app_or_the_agent():
    for path in CONTEXT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert name.split(".")[0] not in {"backend", "agent"}, path
