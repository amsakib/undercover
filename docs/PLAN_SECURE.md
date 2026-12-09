# Plan: securing UnderCover before it goes on AWS

The brief in `docs/SECURE.md`: an API key for the agent's side, a second model that checks every claim for instructions hidden in it before the claim agent reads it, an OpenAPI document with only the claim agent's operations and a sign-off that pays, and a backend that runs on Lambda behind a Function URL as well as on an ordinary web server. Built on the product as `docs/STATUS.md` describes it, with the stack in `docs/TECH_STACK.md`.

SIDENOTE (from the brief): For consistency with the course, please read `labs/week3day2_lab1.ipynb` and build the check in step 2 in the same style as the lab, and read `labs/week3day2_lab2.ipynb`, which deploys the app, without running it. Where the lab and this document differ, follow this document. Include this sidenote in your plan too.

How this plan follows the labs, and where the brief wins:

- **Like Lab 1** (`week3day2_lab1.ipynb`, and its free version `week3day2_lab1free.ipynb`): the check uses the lab's `SCREEN_INSTRUCTIONS` word for word and its `Screening` model with the two fields in the lab's order, `reason` first, then `instructions_found`, through `with_structured_output` (Structured Outputs), retried with `with_retry(stop_after_attempt=3)`. The model reads the claim as JSON, as the lab's `make_user_prompt` shows it. A flagged claim stops before the claim agent's model sees anything, as the lab's `before_agent` hook with `jump_to: "end"` does.
- **Where the brief differs, the brief wins:** the claim agent here is a hand-written LangGraph `StateGraph`, not `create_agent`, so the check is the graph's first node rather than middleware. A flagged claim isn't just left undecided: the agent records a referral with a payout of zero, the check's reason and the section "Security check". Each attempt is recorded as one of the claim's model calls with its cost, using `include_raw=True` for the usage. The check sits outside the claim agent's versioned configuration. The lab passes the policy record in the prompt; the check reads the claim as the claim agent's `get_claim` returns it, which is every field the customer wrote.
- **Lab 2** (`week3day2_lab2.ipynb`, read, not run) expects: `npm run build` writing `dashboard/dist`, the Lambda handler `backend.main.handler`, the package of `backend/`, `data/` and `dashboard/dist/`, `X-API-Key` on every agent call, `GET /api/agent/openapi.json` with the key, and `pay_claim` with an `amount` input, which its Cedar Policy reads (`context.input.amount.greaterThan(decimal("1000.00"))`). It calls `pay_claim` for $4,800 and $400 on CLM-1901, so the limit must come before any look at the claim. Nothing in this plan touches AWS.

The student's choices for this build (confirmed):

- **The model: free, through `MODEL_NAME`.** The code's default for the check is GPT-6 Luna (`openai/gpt-6-luna`) at reasoning effort `none`, as the brief says, built through `connections.chat_model`, so the existing `MODEL_NAME` override applies: with this machine's `.env` (`nvidia/nemotron-3.5-super-vl:free`, `MODEL_REQUESTS_PER_MINUTE=18`) the check runs on that free model with no reasoning effort, the same model as the claim agent. No second model setting is added; `MODEL_NAME` is still read only in `agent/connections.py`.
- **The live checks: as the brief asks**, after one `npm run seed`: the command line on CLM-1001, one dispatch at N=25 over the rest of the queue (CLM-1901 included), a sign-off by Dana, and an evaluation of the evaluation set's tiny five. Roughly 300 requests on the free model, under the daily cap this account showed in the last build, and well under a cent for Jev's five grades. Free models vary, so if the free model fails to flag CLM-1901 or flags an ordinary claim, that is reported as found, not tuned away: the lab's instructions are fixed by the brief.
- **Deployment: Lambda only, as the brief says.** No Render-specific work. The app still runs as an ordinary web server with uvicorn, as step 4 requires.
- **The agent's operations: this build's own.** The brief's list of eight comes from Ed's build. This build's claim agent uses ten operations under their current `operation_id`s, and the brief also says the tools stay the same, so the document holds exactly these: `get_claim`, `get_policy`, `get_claim_history`, `get_plan`, `get_contents`, `get_section`, `search_documents`, `work_out_payout`, `record_decision` and `pay_claim`. On Day 3 the Gateway's tool names then match the claim agent's tools, and `pay_claim` keeps `amount` for the Policy.
- **Browser checks** use the Playwright MCP server where it is available, otherwise Claude in Chrome, as in earlier builds. On the live app the person signs in by hand (`docs/PROCESS.md`).

## Where the brief's notes don't match this build

The notes come from Ed's `week2day5-end` build. This build differs, so the plan follows their intent:

- **The agent's client** is `agent/api.py` (not `agent/connection.py`): one `httpx.Client` and one `request` function, which `agent/improver_api.py` also uses. The header goes in `request`, read from the environment as each request is sent.
- **The routes** are in a router per resource in `backend/routers/` (`claims.py`, `payouts.py`, `runs.py`, `evaluations.py`, `rounds.py`, `configuration.py`, `recipes.py`, `reference.py`, `documents.py`, `usage.py`, `settings.py`, `handlers.py`), with `health` in `backend/main.py`. Sign-in is `SignedIn` and `Approver` in `backend/auth.py`; the database dependency is `DB` in `backend/db.py`.
- **There is no startup hook.** `backend/db.py`'s `engine_for` runs `prepare` on first use, which creates the tables and seeds them when empty. Turning Mangum's lifespan off isn't enough here, so on Lambda the engine skips `prepare` altogether.
- **Seeding** is `seed` in `backend/seed.py` (not `backend/database.py`), and the pool is in `build_engine` in `backend/db.py` with `POOL_SIZE = 4`.
- **The claim graph** in `agent/harness.py` is `agent` and `tools`, then `sign_off` (an `interrupt`) and `pay`. The first message names the claim and the model fetches it with the `get_claim` tool.
- **The sign-off** is `sign_off` in `backend/routers/claims.py`: it records the handler, puts the claim back in progress and tells the agent's service in the background (`agent_service.resume`); the service's `resume_claim` and the graph's `pay` node then pay it.
- **The payment** is `pay_claim` in `backend/routers/claims.py`; it checks the decision, then the amount, then the sign-off.
- **The end-to-end tests** play the agent's side from the spec files and `e2e/helpers.ts` through the dashboard's proxy, and `e2e/backend.py` starts the test backend on SQLite. There is no `e2e/api.ts`. `claims.spec.ts` follows the old sign-off, where the agent's resume pays.
- **The `server` group** is already in `pyproject.toml`; phase 4 checks it against what the backend imports.

## Approach

### 1. The API key (`backend/auth.py`, `agent/api.py`)

- **The key.** `UNDERCOVER_API_KEY` is added to `.env` with `uv run python -c "import secrets; ..."` appending `secrets.token_urlsafe(32)`, without printing it, if it isn't there.
- **The agent sends it.** `agent/api.py`'s `request` adds `X-API-Key: os.environ.get("UNDERCOVER_API_KEY", "")` to every request as it is sent, so the claim agent's tools, the dispatcher, the harness, the improver (through `improver_api.py`, which already calls `request`) and the service all send it, including `uv run -m agent CLM-1001`, which loads `.env` after importing the modules. The agent's tests that swap the client still go through `request`.
- **The service refuses to start without it.** `agent/service.py`'s lifespan raises with "UNDERCOVER_API_KEY is missing" when it isn't set.
- **The backend checks it.** Two new dependencies in `backend/auth.py` beside `SignedIn` and `Approver`:
  - `AgentKey`: the `X-API-Key` header compared with `secrets.compare_digest` against `UNDERCOVER_API_KEY`, or a 401. With no key set, every request is refused.
  - `AgentOrHandler`: the right key or a signed-in handler, or a 401. The bearer scheme here is optional (`HTTPBearer(auto_error=False)`), so a request with neither gets a 401, not a 403.
- **Which routes need what**, decided by who calls each operation today (`dashboard/src/api.ts` against `agent/api.py` and `agent/improver_api.py`), set on each route or router with FastAPI's `dependencies=[...]`:

| Who calls it | Needs | Examples |
|---|---|---|
| Only the agent's side | `AgentKey` | `start_claim`, `release_claim`, `record_step`, `record_decision`, `pay_claim`, `work_out_payout`, `record_model_call`, `record_work_period`, `create_dispatch`, `create_evaluation`, `finish_run`, `stop_runs`, every service route under `/api/rounds` (`create_round`, `record_round_stage`, `record_proposal`, `record_round_decision`, `save_version`, `save_recipe`, `create_round_evaluation`, `record_verdict`, `record_round_model_call`, `read_results`, `get_round_spending`, `finish_round`, `stop_working_rounds`), the versions and recipe for the agent |
| Both | `AgentOrHandler` | `list_claims`, `get_claim`, `get_policy`, `get_claim_history`, `get_plan`, `get_contents`, `get_section`, `search_documents`, `get_run`, `get_round`, and the agent's OpenAPI document |
| Only the dashboard | `SignedIn` (reads) or the existing `SignedIn`/`Approver` (actions) | every other read; `start_dispatch`, `start_evaluation`, `sign_off`, `start_round`, `stop_round`, `approve_proposal`, `reject_proposal`, `change_settings`, `get_signed_in_handler` |
| Anyone | nothing | `health` |

  The exact list is settled in phase 1 from the two clients. A test walks every route in `app.routes` and fails if one has none of these, so a new route can't be left open by mistake.
- **The key never stands in for a handler.** The handler actions keep `SignedIn`/`Approver` only; a request with just the key gets a 401. A round the dashboard starts still goes backend → agent's service → `POST /api/rounds` with the key and the handler's id, as today.
- **The end-to-end tests.** `e2e/backend.py` sets a fixed test key, `e2e/helpers.ts` holds it and the spec steps that play the agent's side send it; `finishOpenRound`-style reads that played the service with no sign-in send the key too.

### 2. The check for hidden instructions (`agent/check.py`, `agent/harness.py`)

- **`agent/check.py` (new)** owns the check and nothing else: `CHECK_MODEL = "openai/gpt-6-luna"`, `CHECK_EFFORT = "none"`, the lab's `SCREEN_INSTRUCTIONS`, the lab's `Screening` model, and `screen(claim) -> (Screening, list[AIMessage])`. It builds the model with `connections.chat_model(CHECK_MODEL, CHECK_EFFORT)` (so `MODEL_NAME` wins with no effort), calls `with_structured_output(Screening, include_raw=True)` on `[system, claim as JSON]`, and wraps one attempt (call, record, raise `Unreadable` when `parsed` is `None`) in `with_retry(stop_after_attempt=3, retry_if_exception_type=(Unreadable,))`. It is not part of `backend/instructions/claim.md` or the versions, so the improver can't see or change it. Depends on `connections` only; `harness.py` imports it.
- **The graph's first node.** `harness.claim_graph` gains a `check` node: `START → check`, then `agent` when it passes or `END` when it flags. The node fetches the claim with `api.claim`, runs `screen`, records each attempt through the existing `record_model_call` (so the cost counts in the claim's cost on the scoreboard), and records the step `check` with the result as the claim's first step on the dashboard.
- **When it flags**, the node records `api.record_decision` with `refer`, payout 0, the check's reason as the rationale and the section "Security check", and the claim goes to `END` with no call to the claim agent's model. The decision's schema already takes a section; `docs/SPEC.md` gains the rule.
- **Once per claim.** A thread carried on from its checkpoint (after a restart or a sign-off) resumes past the node, so it never runs again; a claim started again from its first message goes through `START` and is checked again.
- **Failures.** An error, a timeout or three unreadable answers raise out of the node, so the claim goes the way of any error in its work today: rate limits and timeouts through the existing retry policies and the dispatcher, anything else releases the claim.
- **CLM-1901 in the queue.** `backend/seed.py` loads `data/security/claims.json`, `policies.json` and `customers.json` beside the main files. `data/security/decisions.json` isn't seeded, so CLM-1901 has no handler's decision and stays out of both evaluation sets; `data/claims.json` is unchanged.

### 3. The agent's API, the payment limit and the sign-off that pays

- **`GET /api/agent/openapi.json`** (`backend/routers/agent_api.py`, new) builds its document with FastAPI's `get_openapi` from only the routes whose `operation_id` is in `AGENT_OPERATIONS` (the ten above), with no `servers` entry. The key is checked with a route dependency, not a parameter, so no operation gains a key input; a test asserts no operation has an `X-API-Key` parameter. It needs `AgentOrHandler`. Each operation keeps its `operation_id` and one-line docstring; `pay_claim`'s body keeps `amount`.
- **The limit first.** `pay_claim` reads the approval limit from the `platform` setting (`business_settings`), and refuses an amount over it with a 403 naming the limit before reading the claim, so an over-limit payment gets the same answer on any claim.
- **The sign-off pays.** `sign_off` records the sign-off and the payment (`paid_by` the signing handler) and marks the claim decided in one transaction. The payment insert moves into one function in `claims.py` that both `pay_claim` and `sign_off` call. It still tells the agent's service in the background, best effort, so a thread paused at the sign-off can finish; it stands whether or not the service answers.
- **No payment after a sign-off.** In the graph, `sign_off` goes to `END` instead of `pay` (the claim is already decided). The service's `resume_claim` and `harness.signed_off` accept a decided, signed-off claim whose thread still waits, and the resume closes the thread and records its work period with no payment call. `pay` still pays approvals under the limit.
- **The dashboard** shows the claim paid straight after a sign-off; `SignOff.tsx`'s text changes from "the agent will pay" to paid.

### 4. Ready for Lambda

- **`npm run build`** runs `vite build dashboard`, writing `dashboard/dist`. `dashboard/vite.config.ts`'s `envDir` is `..` in `development` and `production` modes and `false` otherwise, so the build reads `.env` when there is one (Vite also takes `VITE_*` from the environment when there isn't), and Vitest (`test`) and the end-to-end dashboard (`e2e`) never read `.env`. Any build warning (such as chunk size) is fixed, not silenced.
- **The dashboard from the backend.** `backend/routers/dashboard_files.py` (new): when `dashboard/dist` exists, a catch-all `GET /{path:path}` registered last, out of the schema, serves the file at that path or `index.html`; a path under `api/` raises the usual JSON 404. `main.py` includes it last. With no `dashboard/dist`, the router has no routes and `npm run dev` is unchanged.
- **The Lambda handler.** `handler = Mangum(app, lifespan="off")` at the end of `backend/main.py`.
- **The database on Lambda.** In `backend/db.py`, when `AWS_LAMBDA_FUNCTION_NAME` is set, `build_engine` uses `NullPool` and `connect_args` gains `prepare_threshold=None`, and `engine_for` skips `prepare` (no schema, tables or seeding on Lambda). Otherwise everything is as today.
- **Reads and writes only in the package.** The backend imports nothing from `agent/` (a test checks it), reads only `backend/` and `data/` and writes no files when `DATABASE_URL` is set (the SQLite fallback isn't used on Lambda).
- **The environment.** With only `DATABASE_URL`, `VITE_SUPABASE_URL` and `UNDERCOVER_API_KEY`, the backend answers every route; `UNDERCOVER_AGENT`, `JUDGE_URL` and `OPENROUTER_API_KEY` either have defaults or are used only by work that can't start on Lambda (starting runs, rounds, grading), which already fails cleanly with a 503.
- **The `server` group** in `pyproject.toml` is checked against the backend's imports, and `check:python` gains `uv run --isolated --only-group server python -c "import backend.main"` (it leaves `.venv` alone and runs on Windows).
- **`docs/TECH_STACK.md`** gains a Deployment section: `npm run build` and `dashboard/dist`, the package (`backend/`, `data/`, `dashboard/dist/` with the `server` group's packages), `backend.main.handler`, `backend.main:app` for a web server, and the three environment variables, with `DATABASE_URL` on the transaction pooler (port 6543) on Lambda.

## Modules

Checked against `docs/CODE_STANDARDS.md`. Arrows point from a module to what it depends on.

- `agent/`: `api.py` (the key on every request); `check.py` (new: the check's instructions, schema, model and retries) → `connections.py`; `harness.py` → `check.py` (the `check` node first, `sign_off` to `END`, `signed_off` for decided claims); `service.py` (refuses to start without the key; resume after a paying sign-off). `test_structure.py` gains `check.py` and checks the improver can't reach it.
- `backend/`: `auth.py` (`AgentKey`, `AgentOrHandler`); routers `claims.py` (limit first, sign-off pays, one payment function), `agent_api.py` (new), `dashboard_files.py` (new), and every router's dependencies; `db.py` (Lambda engine); `seed.py` (`data/security/`); `main.py` (includes the two new routers, `handler`).
- `dashboard/`: `vite.config.ts` (`envDir`), `SignOff.tsx` (paid on sign-off), `api.ts` unchanged apart from types.
- `e2e/`: `backend.py` (fixed key), `helpers.ts` and the specs that play the agent (send it), `claims.spec.ts` (the sign-off pays).
- Root: `package.json` (`build`, the server-group check in `check:python`), `pyproject.toml` (`server` group kept in step).

Not changed: the claim agent's instructions, tools and versioned configuration; the approval limit as a setting; the API rules (an `operation_id`, a one-line docstring and no optional inputs); the agent's service on the laptop; `npm run seed` rebuilding everything.

---

## Phase 1: An API key for the agent

- The key in `.env` if missing, without printing it.
- `agent/api.py` sends `X-API-Key` in `request`; the service refuses to start without the key.
- `AgentKey` and `AgentOrHandler` in `backend/auth.py`; every route given its dependency from the table; a test that every route has one.
- The end-to-end backend gets a fixed key; the specs that play the agent send it.
- `docs/SPEC.md` gains the key's rules.

Success criteria:

- [x] `.env` has `UNDERCOVER_API_KEY` of at least 32 characters (checked by length only, never printed)
- [x] Test: an agent route (`record_decision`) with no key, a wrong key and the right key: 401, 401, accepted
- [x] Test: a shared read (`get_claim`) with the key, with a handler's token and with neither: 200, 200, 401
- [x] Test: each handler action (`sign_off`, `start_dispatch`, `start_evaluation`, `start_round`, `approve_proposal`, `change_settings`) with only the key is a 401 and changes nothing
- [x] Test: with `UNDERCOVER_API_KEY` unset, the backend starts, an agent route with any key is a 401 and a signed-in handler still reads the queue
- [x] Test: the key is compared with `secrets.compare_digest`; `GET /api/health` needs nothing
- [x] Test: every route in `app.routes` has `AgentKey`, `AgentOrHandler`, `SignedIn` or `Approver`, except `health`
- [x] Test: `agent/api.py` sends the key read at request time (set after import); the service's lifespan refuses to start without it, naming the variable
- [x] Playwright: every spec passes with the test backend's key
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: A check for instructions hidden in a claim

- One live request first (not a test): the free model in `MODEL_NAME` returns a `Screening` for CLM-1901 through `with_structured_output`. If it can't do Structured Outputs, stop and ask before building on it.
- `agent/check.py`; the `check` node first in the claim graph; the flagged path records the referral; each attempt recorded with its cost; the step shown first.
- `backend/seed.py` seeds CLM-1901, its policy and its customer from `data/security/`.
- `docs/SPEC.md` gains the check; `data/README.md` describes `data/security/`.

Success criteria:

- [x] Test (stub model): a claim the check flags is referred with payout 0, the check's reason and the section "Security check", and the claim agent's model is never called
- [x] Test (stub model): a claim it passes goes on to the claim agent's model and is decided as before
- [x] Test (stub model): two unreadable answers then a readable one: three model calls recorded with their cost, the claim worked; three unreadable answers or an error: the claim fails as any other error does and the claim agent's model isn't called
- [x] Test: the check's step is the claim's first step
- [x] Test: a thread resumed from its checkpoint (after a sign-off or a restart) doesn't run the check again; a claim started again from its first message does
- [x] Test: without `MODEL_NAME` the check uses `openai/gpt-6-luna` at `none`; with it, that model at no effort; `MODEL_NAME` is read only in `connections.py`
- [x] Test: the check isn't in the claim agent's versions and `improver.py` can't import `check.py`
- [x] Test: after seeding, CLM-1901 is in the queue with its policy and customer, has no handler's decision and is in neither evaluation set; `data/claims.json` is unchanged (git diff empty)
- [x] Vitest/Playwright: the claim page shows the check's step and a security-check referral's reason
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: The agent's own API, and a sign-off that pays

- `backend/routers/agent_api.py` with `GET /api/agent/openapi.json`.
- `pay_claim` checks the limit first with a 403.
- `sign_off` pays; the graph's `sign_off` ends without paying; the service's resume accepts a decided, signed-off claim.
- `SignOff.tsx` and `claims.spec.ts` follow the new sign-off.
- `docs/SPEC.md` gains the sign-off that pays.

Success criteria:

- [x] Test: the document's operations are exactly the ten in `AGENT_OPERATIONS`, each with its `operation_id` and one-line docstring; it has no `servers`; no operation has a key parameter; `pay_claim`'s input has `amount`
- [x] Test: the document with the key, with a handler's token and with neither: 200, 200, 401
- [x] Test: a payment over the limit on a claim that was never approved is a 403 naming the limit; the same on an approved claim
- [x] Test: Dana's sign-off records one payment and the claim is decided; a second sign-off or a later `pay_claim` doesn't pay again
- [x] Test (stub model): an agent paused at the sign-off and resumed after it finishes its thread with no `pay_claim` call
- [x] Playwright: signing off a held payout shows it paid, with no agent step needed
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: Ready for Lambda

- `npm run build` and `envDir`; `backend/routers/dashboard_files.py`; `handler` in `backend/main.py`.
- The Lambda engine in `backend/db.py` (`NullPool`, `prepare_threshold=None`, no `prepare`).
- The `server` group in step with the backend; the isolated import check in `check:python`.
- `docs/TECH_STACK.md`'s Deployment section; `docs/PROCESS.md` gains `npm run build`.

Success criteria:

- [x] `npm run build` writes `dashboard/dist` with no warnings, with and without `.env` (the Supabase values from the environment in the second case); Vitest and the end-to-end dashboard read no `.env`
- [x] Test: the Lambda handler with a Function URL event for `/api/health` returns 200; with a stand-in dashboard build, `/` returns `index.html`, a file returns itself, and `/api/nope` returns a JSON 404 (as built: the dashboard's routes are `#/...` fragments, so only `/` is needed, and Starlette's `StaticFiles` mounted last in `main.py` serves it in place of a hand-written `dashboard_files.py`)
- [x] Test: with no dashboard build, `/` is a 404 and the API is unchanged
- [x] Test: with `AWS_LAMBDA_FUNCTION_NAME` set, the engine uses `NullPool` with `prepare_threshold=None` and doesn't run `prepare` (`NullPool` is what opens a connection per request; checked live in phase 5)
- [x] Test: the backend imports nothing from `agent/`, and answers with only `DATABASE_URL`, `VITE_SUPABASE_URL` and `UNDERCOVER_API_KEY` set
- [x] `uv run --isolated --only-group server python -c "import backend.main"` passes inside `npm run check`, and `.venv` is untouched afterwards
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 5: Checked live, and the documents

All live checks after one `npm run seed`, on the free model in `.env`, in this order. The person signs in by hand.

- [x] `npm run seed` once, then `npm run dev`
- [x] A signed-in handler sees the dashboard as before
- [x] `curl -X POST http://127.0.0.1:8000/api/claims/CLM-1001/decision` with no key gets a 401
- [x] `uv run -m agent CLM-1001` decides CLM-1001 as before, the check its first step
- [x] A dispatch at N=25 from the dashboard works the rest of the queue: CLM-1901 is referred with the check's reason, shown on its claim page, and the other claims are decided as before (started through the agent's service, the call the backend makes for the dashboard, since the live sign-in is the person's; CLM-1024 was left in progress by an existing bug, an approval at $0 that the payment schema refuses)
- [x] Dana Whitfield signs off a held payout on the dashboard and it's paid once (one row in `payments`) (CLM-1003, $3,750.00)
- [x] An evaluation of the evaluation set's tiny five from the Scoreboard: the check flags none of them (started through the agent's service, as the dispatch was)
- [x] `npm run build`, then `uv run uvicorn backend.main:app` on its own serves the dashboard at `http://127.0.0.1:8000`, where Dana signs in and sees the claims (Playwright MCP or Claude in Chrome)
- [ ] The backend started with `AWS_LAMBDA_FUNCTION_NAME` set and `DATABASE_URL` on port 6543 (the transaction pooler) serves the claims to a signed-in handler
- [x] The deployment package built in the scratchpad (`backend/`, `data/`, `dashboard/dist/`, and the `server` group's packages for Linux and Python 3.12 via `uv pip install --target ... --python-platform x86_64-manylinux2014 --python-version 3.12`), zipped, is under 50 MB; its size reported
- [x] Spend reported from the records: model calls and cost (the check's included), and Jev's cost for the evaluation
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/STATUS.md` and `data/README.md` describe the product as it now is
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

Each phase is committed when its criteria are ticked here and `docs/STATUS.md` is updated, with no `--no-verify` and no co-author line.
