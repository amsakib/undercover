# Code standards

1. Keep it simple, do not overcomplicate. Simple means easy to read and change, not the fewest files.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.

## Structure

7. One module has one job, and modules depend in one direction. Nothing reaches into another module's helpers or into an entry point.
   - `agent/`: `api.py` (every call to the backend, at `UNDERCOVER_API`) and `connections.py` (the model on OpenRouter, the checkpointer, Langfuse, the AWS session and the memory store, for every graph in the agent) and `memory.py` (what is saved to and searched in the memory of each customer) sit at the bottom; `mcp_calls.py` (the one way to call a tool on an MCP server) ← one module for each route the tools take: `gateway.py` (the AgentCore Gateway at `UNDERCOVER_GATEWAY_URL`, signed with SigV4) and `direct.py` (the app through `api.py`, and the context layer at `UNDERCOVER_CONTEXT`) ← `tools.py` (every tool, the route a claim takes, and the state the tools share) and `check.py` (the check for instructions hidden in a claim, on a model of its own) ← `steps.py` (the steps a claim shows, from each update of its graph) and `graph.py` (the claim agent's graph: its state, nodes and edges) ← `harness.py` (runs the claim agent, records the steps, the cost and the time, saves progress, recovers) ← `dispatcher.py` (works a run's claims N at once, with no model) and `__main__.py` (the command line); `improver_api.py` (the improver's calls to the backend, imported only by `improver.py`) ← `improver.py` (the improver, which runs evaluations through `dispatcher.py`); `service.py` (the agent's service, which starts runs and rounds and resumes claims after a sign-off) depends on `dispatcher.py`, `harness.py` and `improver.py`.
   - `backend/`: `main.py` only puts the app together. Routes live in a router per resource in `backend/routers/`, request bodies in `schemas.py`, the database and its request dependency in `db.py`, and what several routers share about a record in a `*_records.py` module, such as `claim_records.py`.
   - `dashboard/src/`: `api.ts` holds every call to the backend and its types, and `auth.ts` the one Supabase client; components only render.
8. One way to reach each outside system, with its address in one place. The claim agent calls the backend only through `agent/api.py`, an MCP server only through `agent/mcp_calls.py`, the Gateway only through `agent/gateway.py` and the context layer directly only through `agent/direct.py`, and the improver calls the backend only through `agent/improver_api.py`, the dashboard only through `dashboard/src/api.ts`, and only `dashboard/src/auth.ts` reaches Supabase Auth. No URL or path strings anywhere else. Tests in `agent/tests/test_structure.py` and `dashboard/src/structure.test.ts` enforce this.
9. Each value has one home. A business number, such as the payout limit or the number of attempts, lives in `data/` or the backend, never copied into the agent or the dashboard.
10. Use the framework's own way before writing your own: FastAPI routers, dependencies and validation (a `Literal` path parameter, not a hand-written 404); LangGraph's own nodes, `RetryPolicy`, `ToolNode`, `interrupt()` and checkpointer in a hand-written graph, and `Send`, `max_concurrency`, `RetryPolicy`, `error_handler` and a deferred node to fan work out, not hand-written threads or retry loops; LangChain middleware for retries, limits and tool errors in any `create_agent`; a `context_schema` with tools taking `runtime: ToolRuntime[...]` to share run state, not closures, globals or extra arguments the model must fill in.
11. Split a function that does more than one thing or runs past about 40 lines.

## Agents

12. Keep the harness apart from the business. The harness knows how to run an agent, not what a claim is; UnderCover's rules belong in the tools, the backend, the wording and the manual.
13. An agent's instructions give it a goal, what it has to work with, what done looks like and its boundaries. They are not a numbered script: if the steps are fixed, write code, as choosing the next claim is code in the dispatcher, not a model. A rule that must always hold, such as a cap or "never pay twice", is enforced in code, not asked for in the instructions. The same holds for the improver: the fixed steps of a round (the first evaluations, recording a proposal, the verdict by the rule, the spending limit) are code, and its instructions give it a goal.
