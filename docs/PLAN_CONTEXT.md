# Plan: the context layer, memory and the Gateway for the claim agent

The brief in `docs/CONTEXT.md`: the claim agent calls its tools through the AgentCore Gateway when `UNDERCOVER_GATEWAY_URL` is set, so the Gateway's Policy covers them; the business's definitions, plans, rules, reference data and documents move into a context layer of their own, an MCP server on `context/`; every decision record meets claims manual section 14; the agent remembers each customer in AgentCore Memory; and the claim page shows every step. Built on the product as `docs/STATUS.md` describes it, with the stack in `docs/TECH_STACK.md`.

SIDENOTE (from the brief): For consistency with the course, please read `labs/week3day3.ipynb`, which deploys the app and the context layer, creates the Gateway and the memory, and runs the agent against them, without running it. Where the notebook and this document differ, follow this document. Include this sidenote in your plan too.

What the notebook (read, not run) expects of this build:

- The app's package as on Day 2 (`backend/`, `data/`, `dashboard/dist/`, the `server` group) with the handler `backend.main.handler`, and `GET /api/agent/openapi.json` listing six operations.
- The context layer's package: `context/` without its tests, with the `context` group's Linux packages, the handler `context.server.handler`, no environment variables, behind a Function URL with `AWS_IAM` auth. It lists its tools with `tools/list` on `/mcp` and each has a one-line description.
- Each context file's source in its top-level `source` (YAML) or its front matter (`.md`), and the documents split at `^## (\d+)\. (.+)$`.
- Gateway tools named `undercover-app___<operation>` and `undercover-context___<tool>`, called with flat arguments: `lookup_term(term="unattended")`, `read_section(document="claims_manual", number=14)`, `search_reference_data(query="Lisbon strike")`, `pay_claim(claim_id, amount)` and `record_decision(claim_id, decision, payout, section, reason, decided_by)`. A referral that pays something is refused by the app whatever the claim.
- The memory's strategies on `/customers/{actorId}/facts/` and `/customers/{actorId}/claims/{sessionId}/`; the agent run as `uv run -m agent <claim>` with `UNDERCOVER_API` set to the app on Lambda and `UNDERCOVER_GATEWAY_URL` and `UNDERCOVER_MEMORY_ID` in `.env`.
- Nothing in this plan creates anything on AWS; the notebook does that.

The student's choices for this build (confirmed):

- **The brief's names.** The app's operations and the record take the brief's and the notebook's names: `work_out_payout` becomes `calculate_payout`; the record's `reasons` and `policy_section` become `reason` and `section`, as `context/data_dictionary.yaml` names them; the context layer's documents are `policy_wording` and `claims_manual`, read with `read_section(document, number)` where `number` is an integer. `get_contents` goes: the instructions end with each document's contents instead (step 2.10).
- **The live runs on the default model**, `openai/gpt-6-luna` at `low`, as the brief says: `MODEL_NAME` (and `MODEL_REQUESTS_PER_MINUTE`) are commented out of `.env` for the live runs only and put back afterwards, and the spend is reported.
- **The claim statuses stay as they are.** `context/data_dictionary.yaml` lists `waiting_for_sign_off` and `left_for_handler`; this build's statuses are `awaiting_signoff` and `needs_handler`. The dictionary is data governance's and isn't changed, the app isn't renamed, and the mismatch is recorded in `docs/STATUS.md` for data governance.
- **Browser checks** use the Playwright MCP server. On the live app the person signs in by hand (`docs/PROCESS.md`): Dana signed in once in Playwright's browser at `http://localhost:5173` before the build, and its profile keeps the session for the live checks. If the session is gone by then, everything else is checked and the page checks are left for the person, listed in `docs/STATUS.md`.

## Where the brief's notes don't match this build

The notes come from Ed's `week3day2-end` build. This build differs, so the plan follows their intent:

- **The agent's client** is `agent/api.py` (not `agent/connection.py`). Its URL is fixed at `http://localhost:8000/api`; the notebook sets `UNDERCOVER_API`, so `api.py` reads `UNDERCOVER_API` (default `http://127.0.0.1:8000`) when its first request is sent.
- **The tools** in `agent/tools.py` are ten, under this build's names, and `get_policy` and `get_claim_history` take their id from the model today. `get_section` records its reading as a `read` step itself, not through an artifact.
- **The claim graph** is `claim_graph(llm, instructions)` in `agent/harness.py`: `check`, `agent`, `tools` (a `ToolNode` with `handle_tool_errors=show_refusal`), `sign_off` (an `interrupt`) and `pay`. Steps are recorded by `stream` from each node's update, not by `wrap_tool_call`. There is no `claim_graphs` or `begin`; `first_input` gives the first message. `harness.py` is 471 lines and does several jobs, so phase 1 splits it before anything is added.
- **The instructions don't end with the documents' contents**: the agent lists sections with `get_contents`. There is no `with_contents`; `for_agent` in `backend/version_records.py` serves the agent's instructions.
- **The documents** are split in `seed_document` in `backend/seed.py` (not `backend/documents.py`), under the names `wording` and `manual`, with no version. Seeding is `seed` in `backend/seed.py`. The documents' routes are in `backend/routers/documents.py`: `search_documents`, `get_contents` and `get_section`. Only the agent calls them.
- **The decision** is `record_decision` in `backend/routers/claims.py`, with `Decision` in `backend/schemas.py` (not `DecisionRequest` in `models.py`); the payout is `work_out_payout` in `backend/routers/payouts.py` and `backend/payout.py`; the tables are in `backend/tables.py`.
- **The improver's instructions** are `agent/instructions/improver.md` (not `backend/instructions/improver.md`).
- **The claim page** is `dashboard/src/ClaimPage.tsx` with `DecisionPanel` and `ReadPanel` inside it, and the steps in `dashboard/src/Activity.tsx`; there is no `components/` or `pages/` folder.
- **The end-to-end tests** record decisions through `decide` in `e2e/helpers.ts`.

## Approach

### 0. Restructure first (`agent/harness.py`)

`harness.py` builds the graph, turns updates into steps and runs, retries and recovers claims. Each of the steps below adds to the graph or the steps, so phase 1 first splits it, with no change in behavior:

- `agent/graph.py` (new): `ClaimState`, the nodes, the edges and `claim_graph`.
- `agent/steps.py` (new): turning a node's update into the steps the claim shows.
- `agent/harness.py`: `Assignment`, `work`, `attempt`, `run_graph`, `release`, `in_progress`, `signed_off`, as the one way in.

### 1. Tools from the Gateway (`agent/`)

- **Two routes, one module each.** A route calls one operation of a target and returns its JSON, or raises:
  - `agent/gateway.py` (new) is the Gateway route: it reads `UNDERCOVER_GATEWAY_URL` and calls `<target>___<operation>` as an MCP tool over streamable HTTP, a session for each call, signed by a `SigV4Auth(httpx.Auth)` for `bedrock-agentcore` with the credentials and region of `connections.aws_session()` (a `boto3.Session()`).
  - `agent/direct.py` (new) is the direct route: `undercover-app` operations through `api.py` with the key, and `undercover-context` tools over MCP, unsigned, at `UNDERCOVER_CONTEXT` or `http://127.0.0.1:8006/mcp`.
  - `agent/mcp_calls.py` (new) is the one way both call an MCP tool: `MultiServerMCPClient` from `langchain-mcp-adapters` (its `session` with `call_tool`), run synchronously on an event loop of its own that it creates and closes without setting or clearing the thread's loop, so Mangum and the conftest trap are untouched. A result with `isError` raises `api.Refused` with the text; an `McpError` (the Gateway's Policy, "Tool Execution Denied") raises `GatewayRefused`.
  - The route is chosen when a claim graph is built, from the environment then, so the command line, which loads `.env` after its imports, sees it.
- **Thin tools.** `ClaimContext` gains the claim's `policy_id` and `customer_id`, the `version`, the `route` and whether the run is an evaluation; `harness.work` fills them from the claim it already reads. Each tool in `agent/tools.py` names its target and operation and fills in what the agent knows, so `get_claim`, `get_policy`, `get_claim_history` and `calculate_payout` take no id from the model. Both routes give the model the same tool objects. `record_decision` still ends the agent's work with a `Command` that updates the graph's state.
- **The same claim text.** One function in `tools.py` gives the claim as text; `get_claim` returns it on both routes and `check.py` screens the same text, read straight from the app with the key.
- **What goes where.** The model's tools and the `pay` node go through the route. The agent's bookkeeping (starting a claim, steps, model calls, work periods, release), the check's read of the claim and its referral, runs, versions and the improver stay on `api.py` with the key.
- **Refusals.** An app or context refusal raises `api.Refused` on both routes, which `ToolNode`'s `handle_tool_errors` shows the model as a refusal, as today. A Gateway refusal of a tool raises `GatewayRefused`: the model sees it as a refusal and the claim gets a refusal step labeled as the Gateway's.
- **A payment the Gateway refuses.** The `pay` node catches `GatewayRefused`, calls a new app operation `hold_for_sign_off` (agent's key only, not in the agent's API document) that moves an approved, unpaid claim in progress to `awaiting_signoff` with the Gateway's reason on the decision, and the graph goes on to `sign_off`, so a handler's sign-off pays it. `SignOff.tsx` says the Gateway refused the payment when that reason is there, and that the payout is over the approval limit otherwise.

### 2. The context layer (`context/`, `backend/`)

- **`context/files.py`** (new) reads the seven files once, at import: each YAML file and its `source`, and each document split at `^## (\d+)\. (.+)$` into sections tagged with document, number and title, with its front matter (source, version) kept apart from the sections.
- **`context/server.py`** (new): `build_server()` makes a FastMCP server (`stateless_http=True`, `json_response=True`, read-only annotations, `TransportSecuritySettings(enable_dns_rebinding_protection=False)`) with seven tools, each with a one-line docstring and no optional inputs: `lookup_term(term)`, `describe_fields(record: Literal["claim", "policy", "previous_claim"])`, `get_plan(plan: Literal["economy", "premium", "first"])`, `get_claim_rules()`, `search_reference_data(query)`, `search_documents(query)` and `read_section(document: Literal["policy_wording", "claims_manual"], number: int)`. Every answer names its `file` and that file's `source`; a document search names each section's file. An unknown term answers with the glossary's terms; an unknown section raises a `ToolError`, which the caller sees as a refusal. `handler(event, context)` builds a fresh server for each request: `Mangum(build_server().streamable_http_app(), lifespan="auto")(event, context)`.
- **`context/__main__.py`** (new): `uv run -m context` serves one server with uvicorn at `http://127.0.0.1:8006/mcp`. `package.json` gains `dev:context`, started by `npm run dev` with the others.
- **The `context` group** in `pyproject.toml`: `mcp`, `mangum` and `pyyaml`, exactly what `context.server` imports. `check:python` gains `uv run --isolated --only-group context python -c "import context.server"`. Ruff, pyright, pytest and coverage include `context/`, and `npm run format` formats it.
- **Seeding from `context/`.** `backend/documents.py` (new) owns the documents in the database: splitting a document with its front matter into the `documents` (with a new `version` column) and `sections` tables, each document's contents for the instructions, and the claims manual's version in force. `seed.py` loads the plans from `context/plans.yaml` and the documents from `context/policy_wording.md` and `context/claims_manual.md`, under the names `policy_wording` and `claims_manual`. `data/plans.json`, `data/policy_wording.md` and `data/claims_manual.md` stay as they are, unread. The approval limit and the meal allowance stay in `data/company.json`. `pyyaml` joins the project's dependencies, and the `server` group too since `backend.main` imports the seeding through `db.py`. The context layer and the backend each split documents, because each ships alone; a test checks both give the same sections.
- **The app's documents go.** `backend/routers/documents.py` is deleted (`search_documents`, `get_contents`, `get_section`), and `get_plan` leaves `backend/routers/reference.py` since only the agent called it. `AGENT_OPERATIONS` becomes `get_claim`, `get_policy`, `get_claim_history`, `calculate_payout`, `record_decision`, `pay_claim`.
- **The instructions' contents.** `for_agent` ends the instructions it serves with the contents (each section's number and title) of both documents from the documents table, so versions, diffs and the improver see the instructions as written.

### 3. A complete decision record (`backend/`)

- **The calculation.** A new `calculations` table keeps the latest calculation from `calculate_payout` for each claim and attempt (`claims.attempts`), replaced by the next.
- **The request.** `Decision` becomes `decision`, `payout`, `section`, `reason`, `decided_by`. `backend/section14.py` (new, pure functions) holds the record's rules, each refusal a 422 naming claims manual section 14 and what is missing: a blank reason, section or maker, an approval that pays nothing and a decline or referral that pays something, checked in a route dependency before the claim is read; then an approval with no calculation for this attempt, or a payout that differs from it.
- **The record** gains `calculation` (lines and payout for an approval, none otherwise), `decided_by`, `decided_at` (exists) and `manual_version` from the documents table, under the data dictionary's names, with `reason` and `section` renamed.
- **The maker.** `tools.record_decision` sends `UnderCover Agent, version <n>` from `ClaimContext`; `check.referral` sends `Security check`.
- **`backend/routers/claims.py`** is 307 lines and grows here, so the decision, payment, hold and sign-off routes move to `backend/routers/decisions.py`, and `claims.py` keeps the queue and a claim's lifecycle.
- **Shared test helpers.** One in `agent/tests/stubs.py`, one in `backend/tests/` and `decide` in `e2e/helpers.ts`: record a matching calculation (one `expense` line under `emergency_medical` for the payout, reading the deductible from a first calculation, then the payout plus the deductible), then the decision with a maker. Backend tests may write the calculation row directly. No test's expected payout changes.

### 4. Memory of each customer (`agent/`)

- **The store.** `connections.memory_store()` returns `AgentCoreMemoryStore(memory_id=..., region_name=...)` from `langgraph-checkpoint-aws` (added to the dependencies) when `UNDERCOVER_MEMORY_ID` is set, read when the graph is built, else `None`. The graph is compiled with it as its `store`; checkpoints stay on Supabase.
- **`agent/memory.py`** (new) owns what is remembered: the two events for a decided claim (the claim's summary, `claim_type`, incident date and place and items as a `HumanMessage`; the decision, payout, section and reason as an `AIMessage`, put under `(customer_id, claim_id)`), and the search under `("customers", customer_id)` that returns each memory's text, leaving out the summary of the claim being worked.
- **A `remember` node** after the tools when the model's `record_decision` has recorded a decision, before `pay` or `sign_off`: it saves the two events, records a `memory_save` step with what was saved, and logs a warning and goes on if AgentCore can't be reached. It never runs for a claim the check referred (that ends after `check`), for an evaluation's copy, or with no store.
- **`search_memory(query)`** is in the model's tools only when there is a store and the run isn't an evaluation, decided when the graph is built from the `Assignment`; it records a `memory_search` step with what it found, and an error from AgentCore reaches the model as a refusal.
- **The instructions.** `backend/instructions/claim.md` names the context layer's definitions, plans, rules, reference data and documents, and the memory of the customer, as goals; claim history still counts for repeat claims. `agent/instructions/improver.md`'s sentence on the claim agent's tools names the new ones.

### 5. Every step on the claim page (`backend/`, `agent/`, `dashboard/`)

- **Step kinds.** `Step` (in `schemas.py`, `api.ts` and the steps the agent records) gains a nullable `detail` (JSON, always sent) and the kinds `lookup` (in place of `read`), `memory_search`, `memory_save` and `refusal`. A lookup's detail holds what was looked up (`term`, `plan`, `claim_rules`, `fields`, `reference_search`, `document_search`, `section`) and its file with the file's system, owner and review date; a refusal's says who refused (the app, the context layer or the Gateway).
- **Recording them.** Each context tool returns its answer as the tool's artifact (`response_format="content_and_artifact"`); `steps.py` turns a `ToolMessage` with an artifact into a lookup or a memory step, a `ToolMessage` with status `error` into a refusal, and names each tool call as the route names it (`undercover-context___lookup_term` on the Gateway).
- **The page.** `Activity.tsx` shows the new kinds, refusals standing out and the Gateway's labeled; `ContextUsed.tsx` (new) replaces `ReadPanel` with everything looked up once each, grouped by file with its source; `DecisionPanel.tsx` (moved out of `ClaimPage.tsx`) shows the whole record with the calculation line by line, following `docs/BRAND.md` and the dashboard's plain words.

## Modules

Checked against `docs/CODE_STANDARDS.md`. Arrows point from a module to what it depends on.

- `agent/`: `api.py` (every HTTP call to the app, `UNDERCOVER_API`); `connections.py` (adds the AWS session and the memory store); `mcp_calls.py` (new) → `api`; `gateway.py` (new) → `mcp_calls`, `connections`; `direct.py` (new) → `api`, `mcp_calls`; `memory.py` (new); `tools.py` → `api`, `gateway`, `direct`, `memory`; `check.py` → `connections`, `tools` (the claim's text); `steps.py` (new) → `tools`; `graph.py` (new) → `api`, `check`, `connections`, `memory`, `steps`, `tools`; `harness.py` → `api`, `connections`, `graph`, `steps`, `tools`; the rest as today. `test_structure.py` gets the new arrows, and only `api.py`, `mcp_calls.py` and `gateway.py` may use `httpx`.
- `context/` (new): `files.py` ← `server.py` ← `__main__.py`; `tests/`. It imports nothing from `backend/` or `agent/`, and a test checks it.
- `backend/`: `documents.py` (new), `section14.py` (new), `seed.py`, `tables.py`, `schemas.py`, `version_records.py`, `payout.py` (docstring), routers `decisions.py` (new), `claims.py`, `payouts.py`, `reference.py`, `agent_api.py`; `routers/documents.py` deleted.
- `dashboard/src/`: `api.ts`, `Activity.tsx`, `ContextUsed.tsx` (new), `DecisionPanel.tsx` (new), `ClaimPage.tsx`, `SignOff.tsx`, `testApi.ts`.
- `e2e/`: `helpers.ts` (`decide`), the specs that record decisions.
- Root: `package.json` (`dev:context`, the context group check, format), `pyproject.toml` (`context` group, `pyyaml`, `langgraph-checkpoint-aws`, tool settings).

Not changed: the check for hidden instructions and its model, the approval limit as a setting, the sign-off that pays, the API rules, Langfuse tracing, the agent's service on the laptop, the improver beyond its one sentence, `npm run seed` rebuilding everything, and the files in `context/`.

---

## Phase 1: Tools from the Gateway

- Split `harness.py` into `graph.py`, `steps.py` and `harness.py`, with every existing test still passing unchanged.
- `api.py` reads `UNDERCOVER_API`; `mcp_calls.py`, `gateway.py`, `direct.py`; the route chosen when a graph is built; `ClaimContext` with policy, customer, version and route; the thin tools; one claim text for `get_claim` and the check.
- `hold_for_sign_off` in the app; the `pay` node's Gateway refusal; `SignOff.tsx`'s text.
- Test stand-ins on localhost (uvicorn on a thread, a free port): a stand-in Gateway, a FastMCP server naming its tools `undercover-app___<operation>` and `undercover-context___<tool>`, forwarding to the test app and a stand-in context server, and refusing `pay_claim` over $1,000 with an MCP error that starts "Tool Execution Denied". Fake AWS credentials in the environment; nothing calls AWS.
- `docs/CODE_STANDARDS.md`: the new modules and one module for each route.

Success criteria:

- [x] Test: after the split, every existing agent test passes, changed only where a name moved (`claim_graph`, `CLAIM_TOOLS`, the retry delays), where `api.client` became `api.backend()`, and for `calculate_payout`; and `harness.py`, `graph.py` and `steps.py` each have one job
- [x] Test: on the Gateway route, each of the model's tools calls the stand-in Gateway's `<target>___<operation>` with the claim's id, policy or customer filled in, and every request carries a SigV4 `Authorization` header for `bedrock-agentcore` in the configured region
- [x] Test: both routes give the model the same tool names and input schemas; `get_claim`, `get_policy`, `get_claim_history` and `calculate_payout` take no id
- [x] Test: `get_claim` returns the same text on both routes, and it is the text the check screens
- [x] Test (stub model): a claim decided and paid on the Gateway route, the payment through the stand-in Gateway; the same claim on the direct route
- [x] Test: an app refusal (a 409) reaches the model as a refusal on each route, never as a success
- [x] Test: a Gateway refusal of a tool is recorded on the claim as the Gateway's, and the model goes on to record a decision
- [x] Test: with the approval limit raised to $2,000, an approval of $1,500 that the stand-in Gateway refuses to pay leaves the claim `awaiting_signoff` with the Gateway's reason; Dana's sign-off then pays it once
- [x] Test: `hold_for_sign_off` with a handler's token or no key is a 401; on a claim that isn't approved, is paid or isn't in progress it is a 409; it isn't in the agent's API document
- [x] Test: bookkeeping (start, steps, model calls, work periods, release), the check's read and the runs go to the app directly on the Gateway route
- [x] Test: `UNDERCOVER_GATEWAY_URL`, `UNDERCOVER_CONTEXT` and `UNDERCOVER_API` set after `agent` is imported are used; after an MCP call the main thread still has its event loop
- [x] Vitest: the sign-off panel says the Gateway refused the payment when it did, and the approval limit otherwise
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: The context layer

- `context/files.py`, `context/server.py`, `context/__main__.py`, `context/tests/`; the `context` group and its check; `dev:context` in `npm run dev`; ruff, pyright, pytest and coverage over `context/`.
- `backend/documents.py`; seeding from `context/`; `pyyaml`; the documents' routes and `get_plan` gone; six operations; contents at the end of the agent's instructions.
- The direct route's context tools and the stand-in Gateway's context target on the real context server.
- `docs/SPEC.md` and `data/README.md`: the context layer and where the seeding now reads from.

Success criteria:

- [ ] Test: each tool against the real files: `lookup_term("UNATTENDED")` gives the definition and section 5; an unknown term gives the glossary's terms; `describe_fields("previous_claim")`; `get_plan("first")` with the deductible's benefits and the add-ons; `get_claim_rules()`; `search_reference_data("lisbon STRIKE")` gives the Lisbon fact under `events`; `search_documents`; `read_section("claims_manual", 14)` gives "Records"; `read_section("claims_manual", 99)` is an error
- [ ] Test: every answer names its file with that file's system, owner and review date; a document search names each section's file; no section holds front matter
- [ ] Test: the files are read once at import, never for a request
- [ ] Test: every tool is read-only, has a one-line description and no optional inputs
- [ ] Test: the Lambda handler with Function URL events (a `*.lambda-url.*.on.aws` host), twice in one process, lists the tools and then calls `lookup_term`; both succeed
- [ ] Test: `context/` imports nothing from `backend/` or `agent/`
- [ ] `uv run --isolated --only-group context python -c "import context.server"` passes inside `npm run check`
- [ ] Test: after seeding, the plans match `context/plans.yaml`, the documents are `policy_wording` (version 2026.1) and `claims_manual` (version 2026.2), and the backend's sections match the context layer's
- [ ] Test: the agent's API document has exactly the six operations; `/api/documents/...` and `/api/plans/...` are 404s
- [ ] Test: the agent's instructions end with both documents' contents; a version's stored instructions don't
- [ ] Test: the model's context tools answer on the direct route (a context server on a free port) and on the stand-in Gateway; an unknown section reaches the model as a refusal
- [ ] `uv run -m context` serves `tools/list` at `http://127.0.0.1:8006/mcp` with seven tools (no model, no database)
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: A complete decision record

- The `calculations` table, kept by `calculate_payout`; `backend/section14.py`; `routers/decisions.py`; the record's new and renamed fields; the maker from the agent and the check.
- The shared helpers in the agent's tests, the backend's tests and `e2e/helpers.ts`; the dashboard's types and tests follow the renamed fields.
- `docs/SPEC.md`: the complete record and its refusals.

Success criteria:

- [ ] Test: each request check (blank reason, blank section, blank maker, an approval that pays 0, a decline that pays something, a referral that pays something) is a 422 naming claims manual section 14, the same on a claim that doesn't exist
- [ ] Test: an approval with no calculation on file, with a calculation from an earlier attempt, and with a payout that differs from it: each a 422 naming section 14 and what is missing
- [ ] Test: a complete approval holds its calculation lines and payout, `decided_by`, `decided_at` and `manual_version` 2026.2; a decline and a check's referral hold no calculation, and the referral's maker is "Security check"
- [ ] Test (stub model): the agent's record names "UnderCover Agent, version 1"; after a section 14 refusal the model's next attempt is recorded
- [ ] Test: a sign-off still adds who signed off and when
- [ ] Every existing test that records an approval passes through its suite's one helper, with its expected payouts unchanged
- [ ] Playwright: every spec passes with the helper
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: Memory of each customer

- `langgraph-checkpoint-aws`; `connections.memory_store()`; `agent/memory.py`; the `remember` node; `search_memory` when memory is on and the run isn't an evaluation.
- `backend/instructions/claim.md` and the sentence in `agent/instructions/improver.md`.
- `docs/SPEC.md`: the memory and its limits.

Success criteria:

- [ ] Test (stand-in store): after a decision, two events under `(customer, claim)`: the claim's summary, benefit, incident date and place and items as the customer's message, and the decision, payout, section and reason as the agent's; no story or documents
- [ ] Test: nothing saved for a claim the check referred, nor for an evaluation's copy
- [ ] Test: a thread resumed after the save (a restart, a sign-off) doesn't save again
- [ ] Test: `search_memory` searches only under `("customers", <this claim's customer>)` and leaves out the summary of the claim being worked
- [ ] Test: no `search_memory` tool with no `UNDERCOVER_MEMORY_ID`, or in an evaluation
- [ ] Test: a store that fails logs a warning on save and the claim keeps its decision; a failed search reaches the model as a refusal
- [ ] Test: `UNDERCOVER_MEMORY_ID` set after import is used
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 5: Every step on the claim page, checked live, and the documents

- The step kinds and `detail` in the backend, the agent and `api.ts`; the steps recorded from artifacts and refusals; tool calls named as the route names them.
- `Activity.tsx`, `ContextUsed.tsx`, `DecisionPanel.tsx`.
- `docs/TECH_STACK.md` (Deployment: the context layer's package, handler and auth; the app's package unchanged; the agent's settings), `docs/SPEC.md`, `docs/PROCESS.md` (`uv run -m context`, `npm run dev` starts it), `docs/CODE_STANDARDS.md`, `docs/STATUS.md` (including the statuses mismatch) and `data/README.md`.
- Then the live checks.

Success criteria:

- [ ] Test: each kind of step is recorded: a lookup with its file and source for each of the seven context tools, a memory search with what it found, a memory save with what was saved, a refusal by the app, the section 14 check and the Gateway
- [ ] Test: on the Gateway route tool calls are named `undercover-context___lookup_term`, and by their own names on the direct route
- [ ] Vitest: each step kind; refusals stand out and the Gateway's are labeled; the Context used panel lists each lookup once, grouped by file with its source; the decision panel shows the record with its calculation line by line
- [ ] With `.env` moved out of the way, `npm run check` passes

The live checks, after one `npm run seed`, on the direct route with memory off, on the default model (`MODEL_NAME` and `MODEL_REQUESTS_PER_MINUTE` commented out, then put back):

- [ ] `npm run seed` once, then `npm run dev` with the context layer started beside the rest
- [ ] `uv run -m agent CLM-1001` decides CLM-1001 as before, with a complete decision record (its calculation, maker and manual version)
- [ ] `uv run -m agent CLM-1005`, then `uv run -m agent CLM-1006`: both decided, with lookups in the context layer and no memory tool
- [ ] A dispatch at N=25 works the rest of the queue as before (started through the agent's service, as in earlier builds, since the live sign-in is the person's)
- [ ] An evaluation of the evaluation set's five tiny claims finishes and is scored
- [ ] Dana Whitfield sees on CLM-1005's and CLM-1006's pages the tool calls, the lookups with where each came from, the Context used panel and the decision with its calculation (Playwright MCP server, in the session Dana signed into beforehand)
- [ ] The spend from the records: model calls and cost for each run (the check's included) and Jev's cost for the evaluation
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, `docs/STATUS.md` and `data/README.md` describe the product as it now is
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

Each phase is committed when its criteria are ticked here and `docs/STATUS.md` is updated, with no `--no-verify` and no co-author line.
