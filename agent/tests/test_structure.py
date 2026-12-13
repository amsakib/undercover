"""Guards on how the agent is put together, from docs/CODE_STANDARDS.md."""

import ast
import re
from pathlib import Path

AGENT = Path(__file__).parent.parent
MODULES = [p for p in AGENT.glob("*.py") if p.name != "__init__.py"]
COPILOT = [p for p in AGENT.glob("copilot/*.py") if p.name != "__init__.py"]
PACKAGES = ("agent", "agent.copilot")


def imports(path):
    """The agent package's modules that a module imports, the Copilot's as
    `copilot.<name>`."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names if a.name.startswith("agent")}
        elif isinstance(node, ast.ImportFrom) and node.module in PACKAGES:
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module} if node.module.startswith("agent.") else set()
    return {name.removeprefix("agent.") for name in found}


CLIENTS = {"api.py", "improver_api.py", "mcp_calls.py", "gateway.py"}


def test_only_the_clients_talk_to_the_backend():
    for path in MODULES + COPILOT:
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
        "context_tools.py": {"direct", "gateway", "mcp_calls"},
        "tools.py": {"api", "context_tools", "gateway", "mcp_calls", "memory"},
        "steps.py": {"context_tools", "tools"},
        "graph.py": {"api", "check", "connections", "mcp_calls", "memory", "tools"},
        "review.py": set(),
        "heartbeat.py": {"api"},
        "harness.py": {
            "api",
            "connections",
            "context_tools",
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
            "payloads",
        },
        "payloads.py": set(),
        "entrypoint.py": {"harness", "operations", "readiness"},
    }
    assert {p.name for p in MODULES} == set(allowed)
    for path in MODULES:
        assert imports(path) <= allowed[path.name], path


def test_the_copilots_modules_depend_in_one_direction():
    """The Copilot may use the shared modules, and nothing else may use the Copilot."""
    allowed = {
        "api.py": {"api"},
        "needs.py": set(),
        "criteria.py": set(),
        "memory.py": {"copilot.cards", "copilot.tools", "memory"},
        "waiting.py": {"api", "copilot.api"},
        "tools.py": {
            "api",
            "context_tools",
            "copilot.api",
            "copilot.criteria",
            "copilot.needs",
            "copilot.waiting",
        },
        "cards.py": {"api", "copilot.api", "copilot.tools"},
        "graph.py": {
            "connections",
            "copilot.cards",
            "copilot.memory",
            "copilot.tools",
            "graph",
        },
        "turns.py": {
            "connections",
            "context_tools",
            "copilot.api",
            "copilot.cards",
            "copilot.graph",
            "copilot.memory",
            "copilot.needs",
            "copilot.tools",
            "copilot.waiting",
            "graph",
        },
        "operations.py": {"api", "background", "copilot.turns", "payloads"},
        "entrypoint.py": {"copilot.operations", "readiness"},
    }
    assert {p.name for p in COPILOT} == set(allowed)
    for path in COPILOT:
        assert imports(path) <= allowed[path.name], path
    for path in MODULES:
        assert not any(name.startswith("copilot") for name in imports(path)), path


def test_only_the_improver_and_the_operations_use_its_client():
    for path in MODULES:
        if path.name not in {"improver.py", "operations.py"}:
            assert "improver_api" not in imports(path), path
    assert "httpx" not in (AGENT / "improver_api.py").read_text()


def test_the_agent_cant_read_the_evaluations():
    """The claim agent's client has no way to an evaluation's scores, a round, the
    improver's results, the judge's grades or the handlers' decisions."""
    text = (AGENT / "api.py").read_text()
    calls = re.findall(r'request\(\s*"(\w+)",\s*f?"([^"]*)"', text)
    hidden = ("round", "result", "grade", "answer", "recipe", "settings", "evaluation")
    for _, path in calls:
        for word in hidden:
            assert word not in path, path
    assert ("GET", "/claims/{claim_id}") in calls
