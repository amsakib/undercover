"""The UnderCover Copilot as an AgentCore app, the same on a laptop and on AgentCore
Runtime.

`npm run dev` serves it on port 8081, and `runtime/copilot.py` runs it on Runtime. Each
request posts a payload to /invocations, and /ping says whether a turn is going. It asks
for no key, since everything it does carries the handler's sign-in, which the app checks
on every call.
"""

from typing import Any

from bedrock_agentcore import BedrockAgentCoreApp

from agent.copilot import operations
from agent.readiness import Readiness

app = BedrockAgentCoreApp()
readiness = Readiness(("OPENROUTER_API_KEY", "DATABASE_URL"))


@app.entrypoint
def invoke(payload: Any) -> dict[str, Any]:
    """Answer one request, once the Copilot is ready."""
    readiness.ensure()
    return operations.answer(app, payload)
