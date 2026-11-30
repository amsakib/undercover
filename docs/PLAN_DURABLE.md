# Plan: approvals that wait, and work that survives a restart

The brief in `docs/DURABLE.md`: the payout rules in the backend with a tool for the claim agent, every claim traced in Langfuse, the backend's records on Supabase, a claim agent that waits for a handler's sign-off and picks the claim back up, work that survives a restart, and nothing decided or paid twice. Built on the product as `docs/STATUS.md` describes it, with the stack in `docs/TECH_STACK.md`.

SIDENOTE (from the brief): For consistency with the course, please read `labs/week2day3.ipynb` and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

How this plan follows the lab, and where the brief wins:

- **Like the lab:** the claim agent is a `StateGraph` over a `TypedDict` state with `add_messages`; nodes are plain functions that return the parts of the state they change; a prebuilt `ToolNode` runs the tools; conditional edges are small functions that pick the next node; `interrupt()` sits in a node of its own and `Command(resume=...)` carries the handler's answer back; paying is its own node, so code before the interrupt is the only code that runs twice; `PostgresSaver` on a connection with `autocommit=True`, `prepare_threshold=0`, `row_factory=dict_row` and `search_path` set in `options`; `setup()` once; `durability="sync"`; `get_state(config).next` and `.interrupts` to see where a thread stopped. The payout tool is the lab's `calculate_payout` over `work_out_payout`.
- **Where the brief differs, the brief wins:** the decision is recorded by the agent's `record_decision` tool in the backend, not by a structured-output `decide` node; the graph never compares the payout with the limit (the lab's `after_decide` does), it asks the backend; the schema is `undercover`, not `lab`; the thread is stored on the claim, not equal to the claim id, so a failed claim can start afresh on a new thread; payments are made by the backend's `pay_claim`, not by an `INSERT ... ON CONFLICT` in the agent; the payout rules run in the backend, not in the agent's process.

## Approach

### 1. The payout rules belong to the backend

`labs/week2day1_payout.py` becomes `backend/payout.py`: pure functions, no database, no file reads. The plans, add-ons and `deductible_applies_to` come from the tables the backend already seeds from `data/plans.json`; the approval limit and the meal allowance come from the `company` setting seeded from `data/company.json` (each value keeps one home, standard 9). The cash limit ($100, policy wording) and the hotel limit ($350 a room a night) are not in `data/`, so they stay as named constants in `backend/payout.py`, the backend being their home.

A new operation works the payout out for one claim, using that claim's policy, so the claim agent can only ask about its own claim:

| Method and path | `operation_id` | What it does |
|---|---|---|
| `POST /api/claims/{claim_id}/payout` | `work_out_payout` | Takes `benefit`, `lines` and `paid_by_others`. Returns the calculation step by step, the payout and `needs_sign_off`. Changes nothing |

Every field of a line is required (`quantity`, `nights` and `hours` included), so there are no optional inputs. The route lives in its own router, `backend/routers/payouts.py`, so `claims.py` doesn't grow. The claim agent's tool `work_out_payout(benefit, lines, paid_by_others, runtime)` in `agent/tools.py` calls it through `api.py`, with the lab's field descriptions on its `Line` model so the model fills the lines in well.

### 2. Tracing in Langfuse, one session per claim thread

As in `labs/week2day1.ipynb`: Langfuse's `CallbackHandler` in the run's `config`. Each claim runs on a thread named after the claim, such as `CLM-1008-3f2a9c1b`, and that thread id is the trace's `langfuse_session_id` (in the config's `metadata`). Every invocation of the claim's graph (the first run, a resume after a restart, the resume after a sign-off) is one trace in that one session, so everything on a claim is found together. The queue agent's run is traced in a session `run-<id>`. The handler is added only when the Langfuse keys are in the environment, so the tests never reach Langfuse; the Langfuse client flushes itself at exit. Each claim's run starts in a fresh context, so a claim worked inside the queue agent's tool is still a trace of its own in its session.

`load_dotenv` moves out of `harness.py` (where it runs on import, even in tests) into the command line, `__main__.py`; the service gets `.env` from `uv run --env-file .env`, as the backend does. The tests' `conftest.py` also removes `DATABASE_URL` and the Langfuse keys from the environment, so `npm run check` behaves the same with or without `.env`.

### 3. The backend on SQLAlchemy Core, SQLite or Supabase

`backend/db.py` defines every table once as a SQLAlchemy `Table` on one `MetaData`, and every query in the routers is written once with Core (`select`, `insert`, `update`), so it runs unchanged on both databases.

- **Which database:** `DATABASE_URL` in the environment means Supabase (its `postgresql://` URL with the driver set to `postgresql+psycopg`); otherwise SQLite at `UNDERCOVER_DB` or `backend/undercover.db`, as today. Tests and Playwright never set it.
- **The `undercover` schema:** set on every Postgres connection with `options="-c search_path=undercover"`, so tables carry no schema name and the queries stay identical on SQLite. The backend creates the schema if it's missing.
- **Connections:** `pool_size=4, max_overflow=0` on the engine, so the backend never holds more than 4.
- **JSON columns** use SQLAlchemy's `JSON` type in place of hand-written `json.dumps`/`json.loads`. `claims` gains a `customer_id` column, replacing SQLite's `json_extract` in `list_claims`, and a `thread_id` column (section 4).
- **Seeding:** `metadata.create_all` and the seed run on first use when `claims` is empty, as today. `npm run seed` (`uv run --env-file .env -m backend.reseed`) reseeds: on Postgres it drops the `undercover` schema with everything in it, the checkpointer's tables included, and creates and fills it again; on SQLite it drops and recreates the tables. Stop `npm run dev` and any agent run first.
- **Passing `.env`:** `npm run dev` starts the backend with `uv run --env-file .env ...`. The backend itself never reads `.env`.
- `sqlalchemy` moves from the `server` group into the main dependencies.

### 4. The claim lifecycle for a sign-off that resumes, and repeats that count as done

Statuses stay the same. What changes:

```
waiting --start(thread_id)--> in_progress --decision--> decided (decline, refer; approve paid by the agent)
                                   |                \--> awaiting_signoff --sign-off--> in_progress --pay--> decided
                                   |
                                release (only with no decision): attempts 1 -> waiting, 2 -> needs_handler
```

- `start_claim` takes `thread_id` and stores it on the claim; `get_claim` and `list_claims` return it. This is how the agent finds a claim's thread again after a restart, and how a claim that failed with an error starts afresh: the next start stores a new thread.
- `record_decision` on a claim that already has the same decision and payout returns the claim (200) and changes nothing. A different decision, on any claim that has one, is still a 409. Approve under the limit leaves the claim `in_progress` until the payment is made (see below), so the claim is never shown as decided before it's paid.
- `pay_claim` pays an approved claim its payout when the payout is within the limit or a handler has signed off; otherwise 409, whatever the agent does. A repeat of the same payment on a paid claim returns the claim. The payment row also records `signed_off_by` and `signed_off_at` (null under the limit), so "the payment records who signed off and when". Paying moves the claim to `decided`.
- `sign_off` records the handler and the time on the decision, moves the claim from `awaiting_signoff` to `in_progress`, and no longer pays. After the commit it tells the agent's service, as a FastAPI background task, so the response doesn't wait and a service that can't be reached is logged and ignored: the sign-off stands.
- `release_claim` refuses a claim with a decision (409), so a signed-off claim in progress can never go back in the queue.
- The backend reaches the agent's service through one module, `backend/agent.py`, with its address in one place: `UNDERCOVER_AGENT`, or `http://127.0.0.1:8002`.

Decision: an approval under the limit stays `in_progress` until it's paid. The brief makes paying a step straight after the decision, and a crash between the two must leave something the next run picks up. Keeping the claim `in_progress` until the payment means "stopped partway" is always just `in_progress`, and the dashboard never shows a decided-but-unpaid approval. A decline or a referral goes straight to `decided`, as today.

### 5. The claim agent as a hand-written LangGraph graph

`create_agent` and its middleware give way to a `StateGraph` in `agent/harness.py` (the brief: the graph's nodes take the place of the middleware). The queue agent stays on `create_agent` with its middleware.

```
START -> agent --tool calls--> tools --decision recorded--> pay ---------------> END
           ^                     |   \--needs sign-off-->  sign_off -> pay -> END
           |                     |   \--declined/referred-----------------> END
           +-------- otherwise --+
```

- **State** (`ClaimState`, a `TypedDict`): `messages` with `add_messages`, `claim_id`, `model_calls`, and the backend's `status` and `decision` once recorded.
- **`agent` node:** calls the model with the claim tools bound and the claim instructions from the backend, counts the call, and raises once a claim has made 30 model calls (the brief's limit; the code today says 40). Retries come from LangGraph's own `RetryPolicy` on the node: rate limits with the longer backoff (10 s up to 60 s, 4 retries), other retryable provider errors with the shorter one, as the middleware does today.
- **`tools` node:** LangGraph's prebuilt `ToolNode(CLAIM_TOOLS, handle_tool_errors=...)` with a handler for `api.Refused` only, so a backend refusal goes back to the model as the tool result and any other error fails the claim. `ToolNode` gives the tools their `ToolRuntime[ClaimContext]`, so the tools are unchanged. `record_decision` returns a `Command` that updates the state with the backend's `status` and `decision` along with its tool message.
- **`after_tools` edge:** `awaiting_signoff` goes to `sign_off`; an approval in progress goes to `pay`; a decline or a referral ends; no decision yet goes back to `agent`. The graph never compares the payout with the limit: the backend's status says whether a sign-off is needed.
- **`sign_off` node:** `interrupt({"claim_id", "payout"})`. On resume it returns the handler and time it was given, for the trace.
- **`pay` node:** `api.pay(claim_id, payout)`. Rerun after a restart, the backend treats it as done.
- **`pay_claim` is gone** from the claim agent's tools, and `backend/instructions/claim.md` changes to match: the agent works out the payout with `work_out_payout` and records the decision; paying, and waiting for a sign-off, happen after it without the agent.
- **Steps:** `work_claim` streams the graph's updates and records each message as a step, as today; the `__interrupt__` update is recorded as "Waiting for a handler's sign-off".

### 6. Durable progress, resuming, and restarts

- **Checkpointer:** `PostgresSaver` over a `psycopg_pool.ConnectionPool` (`max_size=2`, found live: Supabase's own `pg_net` connection also counts as postgres) on `DATABASE_URL`, with the lab's three settings and `search_path=undercover`; `CREATE SCHEMA IF NOT EXISTS undercover` and `setup()` once per process. Every invocation uses `durability="sync"`. The agent stays synchronous. Without `DATABASE_URL` (the tests) the harness uses an `InMemorySaver`; the tests pass one in, and a "restart" in a test is a new graph on the same saver.
- **Working a claim** (`work_claim`): starts the claim with a new thread id `CLM-xxxx-<8 hex>`, runs the graph, and reports one line: decided, waiting for sign-off, or failed. A failure with an error releases the claim as today, counting the attempt, and deletes its thread, so the next try starts afresh. Ctrl-C or a kill is not an error (`KeyboardInterrupt` is not an `Exception`, and a kill runs no code), so the claim stays `in_progress` with its thread.
- **Resuming a claim** (`resume_claim`): reads the claim's `thread_id` from the backend and the thread from the checkpointer. A thread waiting at `sign_off` on a claim that has been signed off resumes with `Command(resume=...)`; a thread stopped partway resumes with `invoke(None, ...)` and carries on from its last saved step; a claim with no saved step yet starts its thread from the beginning. None of these is a new attempt.
- **A run starts by carrying on:** `run_queue` and `uv run -m agent CLM-1001` first resume every claim that is `in_progress` (stopped partway, or signed off while the agent was away), in place of today's `release_stuck`. A claim waiting for sign-off is left alone.
- **A stopped queue run is finished by the next run:** if the latest run is still `running` when a new run starts, the new run, after carrying on with the stopped claims, closes it with a summary of where each of its claims ended up ("Stopped before it finished; finished by run N"), then starts its own run. Decision: the stopped run is closed, not continued under its old cap, because the queue agent stays on `create_agent` with an in-memory thread; its to-do list and its claims' outcomes are all in the backend, so nothing the handlers see is lost.

### 7. The agent's service

`agent/service.py`, a small FastAPI app and the agent's entry point beside `__main__.py`:

| Method and path | `operation_id` | What it does |
|---|---|---|
| `GET /health` | `health` | Check that the service is running |
| `POST /claims/{claim_id}/resume` | `resume_claim` | Pick a signed-off or stopped claim back up, in the background; returns 202 at once |

On startup it resumes any claim that was signed off while it was down. `npm run dev` starts it beside the backend and the dashboard (`dev:agent`: `uv run --env-file .env -m uvicorn agent.service:app --port 8002`), which works the same on Windows. It runs one claim at a time on one worker thread, which keeps it within its 4 connections; the backend's repeat rules cover the rare case of a run and the service touching the same claim.

Connections at most: backend 4 + service 2 + one `uv run -m agent` 2 = 8, plus Supabase's own `pg_net`, within the brief's 12.

## Modules

Checked against `docs/CODE_STANDARDS.md`. Arrows point from a module to what it depends on.

- `backend/payout.py` (new): the payout rules, pure functions. `backend/routers/payouts.py` (new): the payout operation. `backend/agent.py` (new): the one way the backend reaches the agent's service. `backend/tables.py` (new): every table, once. `backend/seed.py` (new): filling an empty database from `data/`. `backend/db.py`: the engine, preparing and reseeding the database, and the request dependency. `backend/reseed.py` (new): the `npm run seed` command. `backend/routers/*`: rewritten on SQLAlchemy Core.
- `agent/`: `api.py` ← `tools.py` ← `harness.py` ← `__main__.py` and `service.py`. `harness.py` holds the claim graph, the checkpointer, tracing, `work_claim`, `resume_claim` and `run_queue`; `service.py` and `__main__.py` only parse their input and call the harness. `agent/tests/test_structure.py` gets `service.py` in its allowed imports (`harness`, `api`). Its check for path strings is meant to stop modules other than `api.py` calling the backend; `service.py` must declare its own routes, so the check narrows to "no module but `api.py` uses `httpx`, and a path string outside `api.py` may only be a route of the service's own (`@app.` line)". This changes a rule, so it's called out here for your review.
- `dashboard/src/`: `SignOff.tsx` (the button reads "Sign off", and says the agent will pay), `ClaimPage.tsx` (the payment shows who signed off and when), `api.ts` (the new fields).
- `e2e/agent.py` (new): a stand-in for the agent's service on port 8003 that records each resume call.

Not changed: the queue agent and its tools, the dashboard's other pages, `docs/SPEC.md`'s Rules.

Also, `DEFAULT_MODEL` in `harness.py` is `openrouter/free` with DeepSeek commented out, while `docs/TECH_STACK.md` and its own docstring say DeepSeek V4.1 Flash. Phase 1 puts it back to `deepseek/deepseek-v4.1-flash`, so "the default model" in the brief means what the docs say; `MODEL_NAME` still overrides it.

---

## Phase 1: The payout rules and tracing

The two improvements from the team's experiment, first, on the agent as it is today.

- `backend/payout.py`, `backend/routers/payouts.py`, the `Line` and `PayoutRequest` bodies in `schemas.py`.
- The `work_out_payout` tool and `api.work_out_payout`; `claim.md` tells the agent to use it and record the payout it returns.
- Langfuse tracing in `harness.py`, sessions named after each claim's thread; `load_dotenv` moved to `__main__.py`; `DEFAULT_MODEL` back to DeepSeek.

Success criteria:

- [x] Tests on `backend/payout.py`: the lab's suitcase and three T-shirts on an Economy policy with $100 paid by the airline; an electronics item with and without Electronics Plus; cash capped at $100 in all; a hotel for three travelers (two rooms) over two nights; meals without receipts over a 30-hour delay; the deductible only on the benefits in `deductible_applies_to`; trip cancellation capped at the trip cost; a total below zero paying $0.00
- [x] Test: `needs_sign_off` is false at exactly the limit in `data/company.json` and true a cent over it, and changing the stored `company` setting changes the answer
- [x] Tests: `POST /api/claims/CLM-1001/payout` returns the calculation, payout and `needs_sign_off` for that claim's policy and changes nothing; an unknown claim is a 404; a missing line field or an unknown benefit or kind is a 422
- [x] Test: a stub claim agent calls `work_out_payout` and gets the backend's calculation as its tool result
- [x] Test: with no Langfuse keys, the claim agent's config has no callbacks; with keys set (no network), it has a `CallbackHandler` and `langfuse_session_id` equal to the claim's thread id
- [x] `get_instructions("claim")` mentions `work_out_payout`; `backend/instructions/claim.md` still gives a goal, not a script
- [x] With `.env` moved out of the way, `npm run check:python` passes with coverage at or above 80%
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: The backend on SQLAlchemy Core and Supabase

The same API, now on either database, with nothing new built on top yet.

- `backend/db.py` on SQLAlchemy Core with the `undercover` schema and a pool of 4; `backend/tables.py`, `backend/seed.py`, `backend/reseed.py` and `npm run seed`; every router rewritten with Core.
- `customer_id` and `thread_id` columns on `claims` (`thread_id` filled in phase 3).
- `npm run dev:backend` with `uv run --env-file .env`; `sqlalchemy` in the main dependencies.

Success criteria:

- [x] Every existing backend and agent test passes, unchanged except for setup, on SQLite in a temporary file, with no network
- [x] Test: without `DATABASE_URL` the engine is SQLite at `UNDERCOVER_DB`; with a `postgresql://` URL it builds a `postgresql+psycopg` engine with `pool_size` 4, `max_overflow` 0 and `search_path=undercover` (built, not connected)
- [x] Test: reseeding a SQLite database that has decisions, steps and runs leaves 25 waiting claims and nothing else
- [x] No SQL strings in `backend/` outside `db.py`'s schema creation (a grep for `SELECT`, `INSERT`, `UPDATE` finds none in the routers)
- [x] `npm run seed` against Supabase succeeds; through the Supabase MCP server, `undercover` has every table, 25 claims all `waiting`, and nothing in `public` or `lab` was touched
- [x] With `npm run dev:backend`, `curl localhost:8000/api/claims` returns 25 claims from Supabase, starting with `CLM-1001`; `curl "localhost:8000/api/documents/search?query=third%20claim"` returns manual section 9
- [x] With `.env` moved out of the way, `npm run check` passes (Playwright on SQLite as before)
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: The backend's lifecycle for sign-offs and repeats

Everything the graph and the dashboard will need from the backend, built and tested before the agent changes.

- `start_claim` takes `thread_id`; approve under the limit stays `in_progress` until paid; the repeat rules for decisions and payments; `release_claim` refuses a claim with a decision.
- `sign_off` records the handler and the time, moves the claim to `in_progress`, and tells the agent's service through `backend/agent.py` after the commit; `pay_claim` pays after a sign-off and records it on the payment.
- The dashboard: "Sign off", the payment's sign-off details, the claim shown as in progress after a sign-off. `e2e/agent.py`, the stand-in on port 8003, started by `playwright.config.ts` with the e2e backend's `UNDERCOVER_AGENT` pointing at it.
- Until phase 4, the current agent keeps working: `work_claim` passes a thread id, and its `pay_claim` tool is still there.

Success criteria:

- [x] Tests: `start_claim` stores `thread_id` and `get_claim` returns it; approve under the limit is `in_progress` with no payment until `pay_claim`, then `decided`
- [x] Tests: the same decision recorded twice returns the claim and leaves one decision row; a different decision on a decided, awaiting or signed-off claim is a 409; the same payment twice returns the claim and leaves one payment; a different amount is a 409
- [x] Tests: `pay_claim` over the limit is a 409 before a sign-off and succeeds after it, and the payment has `signed_off_by` and `signed_off_at`; under the limit both are null
- [x] Tests: `sign_off` moves the claim to `in_progress` with the handler and time on the decision and no payment; it calls the agent's service once with the claim id after the commit (the call stubbed); with the service unreachable the sign-off still returns 200 and stands
- [x] Test: `release_claim` on a signed-off claim in progress is a 409 and changes nothing
- [x] Vitest: the sign-off panel's button reads "Sign off", and after it the page shows the claim in progress; a paid claim shows who signed off and when
- [x] Playwright: on `#/claims/CLM-1004` approved for $1,250, a payment is refused, a handler signs off on the dashboard, the stand-in on port 8003 receives `CLM-1004`, and the claim shows "In progress"; after a payment through the API it shows paid, with the handler and the time
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: The claim agent as a durable graph

The claim agent rebuilt as a `StateGraph` with the Postgres checkpointer, pausing for a sign-off and carrying on after a restart.

- `ClaimState`, the `agent`, `tools`, `sign_off` and `pay` nodes and their edges; retries as `RetryPolicy`; the 30-call limit; refusals through `ToolNode`.
- The checkpointer (`PostgresSaver` on a pool of 4, or `InMemorySaver`), `durability="sync"`, `work_claim` and `resume_claim`, run start carrying on with every claim in progress, and a stopped run finished by the next one.
- `pay_claim` removed from the claim agent's tools; `claim.md` updated.

Success criteria (every test on a stub model and an `InMemorySaver`):

- [x] Test: approve under the limit is paid by the `pay` node once, and the claim is `decided` with one payment
- [x] Test: approve over the limit stops at `sign_off`: `get_state(config).next` is `("sign_off",)`, the claim is `awaiting_signoff` with no payment, and `work_claim` reports it waiting for sign-off
- [x] Test: after `sign_off` on the backend, `resume_claim` on a fresh graph with the same saver pays the claim once, with the handler and time on the payment; a second `resume_claim` changes nothing
- [x] Test: a run stopped after the claim's first steps (the stub raises `KeyboardInterrupt` after two tool calls) leaves the claim `in_progress`; the next run resumes the same thread from its last step, the stub is not asked for the earlier replies again, `attempts` is unchanged, and the claim ends with one decision
- [x] Test: a stop after `record_decision` reached the backend but before the step was saved reruns the tool on resume, and the backend's repeat rule leaves one decision
- [x] Test: a claim that fails with an error is released with `attempts` 1, its thread is deleted, and the next try starts a new thread from the beginning; the second failure leaves it for a handler
- [x] Tests: decline and refer end without paying; a refusal reaches the model as a tool result; the 31st model call fails the claim; every message is recorded as a step in order; a rate limit that outlasts the retries puts the claim back without counting an attempt and stops the run
- [x] Test: a run that starts while the last run is still `running` resumes its claims in progress, then finishes that run with a summary of its claims, then starts its own
- [x] Test: the claim agent's tools no longer include `pay_claim`, and `work_out_payout` is there
- [x] With `.env` moved out of the way, `npm run check:python` passes with coverage at or above 80%
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 5: The agent's service

The agent's own entry point for picking claims back up, started with everything else.

- `agent/service.py` with `health` and `resume_claim`, resuming signed-off claims on startup; `npm run dev` starts it as `dev:agent`.
- `agent/tests/test_structure.py` updated for `service.py`, as described in Modules.

Success criteria:

- [x] Tests (FastAPI `TestClient`, stub model): `POST /claims/CLM-1004/resume` on a signed-off claim returns 202 and the claim ends paid once; on a claim waiting for sign-off it changes nothing; starting the service resumes a claim signed off while it was down
- [x] Every service operation has an `operation_id`, a one-line docstring and no optional inputs
- [x] `npm run dev` starts the backend on 8000, the agent's service on 8002 and the dashboard on 5173; `curl localhost:8002/health` returns ok; every script is a `uv run` command or a `.mjs` file, so it works on Windows
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 6: Checked live, and the documents

The whole change on Supabase with the real model, then the documents brought up to date. Every live run is reseeded first and capped at five claims.

- [x] `npm run seed`, `npm run dev`, then `uv run -m agent --limit 5` works five claims, and at least one waits for sign-off. Run on `openrouter/free` from this machine's `.env`, as the student chose; the default model is not checked live
- [x] Signed off on the dashboard (through Claude in Chrome, as no Playwright MCP server is set up here), the held claim shows as paid within five seconds, with the handler and the time
- [x] Reseeded, a run killed (SIGTERM, since a background process ignores Ctrl-C) after a claim's first steps leaves it `in_progress`; the next `uv run -m agent --limit 5` carries on with the same `thread_id`, `attempts` unchanged, and the claim has one decision (checked through the API and the Supabase MCP server)
- [x] During the live run, `SELECT count(*) FROM pg_stat_activity WHERE usename = 'postgres'` through the Supabase MCP server stays at or below 12
- [x] Through Langfuse's API, the held claim's session has traces from before and after the sign-off
- [x] `docs/SPEC.md`'s section on working the queue describes waiting for a sign-off and carrying on after a restart; its Rules are unchanged
- [x] `docs/TECH_STACK.md` (SQLAlchemy Core on SQLite or Supabase, the claim agent as a LangGraph graph with the Postgres checkpointer, Langfuse, the agent's service), `docs/PROCESS.md` (`npm run dev` starts three parts, `npm run seed`) and `docs/STATUS.md` (what's built, how to run and reseed it, what was checked live) describe the product as it now is
- [x] With `.env` moved out of the way, `npm run check` passes; the whole change is reviewed once more against `docs/CODE_STANDARDS.md`
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`
