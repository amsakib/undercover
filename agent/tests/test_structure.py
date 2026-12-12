"""Guards on how the agent is put together, from docs/CODE_STANDARDS.md."""

import ast
import re
from pathlib import Path

AGENT = Path(__file__).parent.parent
MODULES = [p for p in AGENT.glob("*.py") if p.name != "__init__.py"]


def imports(path):
    tree = ast.parse(path.read_text())
    return {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "agent"
        for alias in node.names
    } | {
        node.module.removeprefix("agent.")
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module
        and node.module.startswith("agent.")
    }


CLIENTS = {"api.py", "improver_api.py", "mcp_calls.py", "gateway.py"}


def test_only_the_clients_talk_to_the_backend():
    for path in MODULES:
        if path.name not in CLIENTS:
            text = path.read_text()
            assert "httpx" not in text, path
            routes = re.sub(r"@app\.\w+\([^)]*\)", "", text)
            assert '"/' not in routes, path


def test_modules_depend_in_one_direction():
    allowed = {
        "api.py": set(),
        "connections.py": set(),
        "check.py": {"connections"},
        "mcp_calls.py": {"api"},
        "gateway.py": {"connections", "mcp_calls"},
        "direct.py": {"api", "mcp_calls"},
        "memory.py": set(),
        "tools.py": {"api", "direct", "gateway", "mcp_calls", "memory"},
        "steps.py": {"tools"},
        "graph.py": {"api", "check", "connections", "mcp_calls", "memory", "tools"},
        "review.py": set(),
        "heartbeat.py": {"api"},
        "harness.py": {
            "api",
            "connections",
            "graph",
            "review",
            "steps",
            "tools",
        },
        "dispatcher.py": {"api", "harness"},
        "__main__.py": {"api", "harness"},
        "improver_api.py": {"api"},
        "improver.py": {
            "api",
            "connections",
            "dispatcher",
            "harness",
            "improver_api",
        },
        "background.py": {"heartbeat"},
        "readiness.py": {"connections"},
        "operations.py": {
            "api",
            "background",
            "dispatcher",
            "harness",
            "improver",
            "improver_api",
        },
        "entrypoint.py": {"harness", "operations", "readiness"},
    }
    assert {p.name for p in MODULES} == set(allowed)
    for path in MODULES:
        assert imports(path) <= allowed[path.name], path


def test_only_the_improver_and_the_operations_use_its_client():
    for path in MODULES:
        if path.name not in {"improver.py", "operations.py"}:
            assert "improver_api" not in imports(path), path
    assert "httpx" not in (AGENT / "improver_api.py").read_text()


def test_the_agent_cant_read_the_scoreboard():
    """The claim agent's client has no way to an evaluation's scores, a round, the
    improver's results, the judge's grades or the handlers' decisions."""
    text = (AGENT / "api.py").read_text()
    calls = re.findall(r'request\(\s*"(\w+)",\s*f?"([^"]*)"', text)
    hidden = ("round", "result", "grade", "answer", "recipe", "settings", "evaluation")
    for _, path in calls:
        for word in hidden:
            assert word not in path, path
    assert ("GET", "/claims/{claim_id}") in calls
