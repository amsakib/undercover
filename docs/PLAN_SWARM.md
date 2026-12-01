# Plan: a swarm of claim agents and a scoreboard

The brief in `docs/SWARM.md`: a dispatcher with no model in place of the queue agent, working up to N claims at once; problems put right without stopping the dispatch; dispatches started from the dashboard with a summary built from our records; the cost and time of every claim; evaluations on our two labelled sets and a scoreboard; each run's claims found together in Langfuse; and GPT-6 Luna by default. Built on the product as `docs/STATUS.md` describes it, with the stack in `docs/TECH_STACK.md`.

SIDENOTE (from the brief): For consistency with the course, please read `labs/week2day4.ipynb` and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

How this plan follows the lab, and where the brief wins:

- **Like the lab:** the dispatcher is a `StateGraph` with no model over a `TypedDict` state whose `results` list has the `operator.add` reducer; a `list_claims` node picks the claims and a `fan_out` conditional edge returns one `Send("work_claim", ...)` per claim; `max_concurrency` in the config caps how many run at once; the worker node has a `RetryPolicy`; cost comes from `response_metadata["token_usage"]["cost"]` on each model reply (OpenRouter's `usage.cost`); the measures are the lab's `is_right`, `mistake_cost` and `run_scores` (`decision_accuracy`, `accuracy`, `cost_of_mistakes`, `straight_through`, cost, seconds per claim, the run's seconds), with $1,500 for a wrongful decline and $50 for a needless referral; an undecided claim counts as a referral. The lab's assignment (a node that runs once after every claim agent) becomes the `finish_run` node.
- **Where the brief differs, the brief wins:** each claim runs on its own thread with its own checkpoints, never one shared dispatch thread and never a subgraph (the lab's closing note says why); the dispatcher has no checkpointer of its own; the worker calls one harness function, not an agent directly; the retry policy retries only `ModelRateLimitError` and `ModelTimeoutError`, carrying the claim on from its last saved step, and an `error_handler` leaves a claim in progress when the retries run out; other failures go back to the queue and are tried once more in the same dispatch; decisions and the answer key live in the backend, and scoring is done there, never in the agent; each claim's trace is tagged with its run (`langfuse_tags`), not gathered into one trace with a `run_name`.

The student's choices for this build:

- **The model:** the brief makes `openai/gpt-6-luna` with low reasoning effort the default, and the code will. The live runs use the free model in this machine's `.env` (`MODEL_NAME=nvidia/nemotron-3.5-super-vl:free`, `MODEL_REQUESTS_PER_MINUTE=18`), so they run with no reasoning effort set, record it as `none`, and record a model cost of $0.00 (tokens are still recorded). The default model is not checked live.
- **The browser checks** use Claude in Chrome in place of the Playwright MCP server, which isn't installed here.

## Approach

### 1. The default model, and cost and time for every claim

- `DEFAULT_MODEL` becomes `openai/gpt-6-luna` with `reasoning_effort="low"`; `MODEL_NAME` still wins and runs with no reasoning effort. `harness.model_settings()` returns the model's name and its effort (`"low"` or `"none"`), which a run records.
- **What a claim run knows:** `ClaimContext` gains `run_id: int | None`, the dispatch or evaluation it works in, or `None` (one claim from the command line, or the service carrying on after a sign-off).
- **Model calls:** the claim graph's `agent` node takes LangGraph's `runtime: Runtime[ClaimContext]` and, after each reply, records the call through a new backend operation: input and output tokens from `usage_metadata` and the cost from `response_metadata["token_usage"]["cost"]`, with the run. Calls of a failed attempt are kept, so a run's totals include them.
- **Time:** each invocation of a claim's thread (a first run, a carry-on after a restart or a retry, a resume after a sign-off) is one work period, recorded in a `finally` around `run_graph` with its start, finish and run. A thread stops at `interrupt()` and the resume after a sign-off is a new invocation, so a wait for a handler is never counted. A claim's time is the sum of its periods.
- **The backend** gets two tables and one router, `backend/routers/usage.py`:

| Method and path | `operation_id` | What it does |
|---|---|---|
| `POST /api/claims/{claim_id}/model-calls` | `record_model_call` | Takes `run_id` (a number or null), `input_tokens`, `output_tokens`, `cost`. Records one model call |
| `POST /api/claims/{claim_id}/work-periods` | `record_work_period` | Takes `run_id` (a number or null), `started_at`, `finished_at`. Records one stretch of the agent's work on a claim |

  `run_id` is required in each body and may be null, so there are no optional inputs. Tables: `model_calls` (claim, run, tokens, cost, time) and `work_periods` (claim, run, start, finish, seconds).
- **Langfuse:** `thread_config` adds `langfuse_tags: ["run-<id>"]` to the trace's metadata when the claim works in a run, beside the session named after the thread, so each claim keeps its own session and a whole run is found by its tag.

### 2. The dispatcher in place of the queue agent

`agent/dispatcher.py`, the agent's fifth part, a LangGraph graph with no model:

```
START -> list_claims --fan_out: one Send per claim--> work_claim (N at once) --> finish_run (deferred) -> END
                                                        |   ^
                                                        |   +-- Send again once, when the claim went back to the queue
                                                        +-- error_handler: retries ran out, claim left in progress
```

- **State** (`Dispatch`, a `TypedDict`): `run_id`, `keep_waiting`, `skip` (claims the service is resuming), `claims` and `results: Annotated[list[str], operator.add]`. The worker's input is a `ClaimJob` (`claim_id`, `run_id`, `keep_waiting`, `retry`).
- **`list_claims`** reads the run from the backend, which chose its claims when the run was created (section 3), and drops any claim in `skip`.
- **`fan_out`** returns `Send("work_claim", job)` for each claim; `dispatch(run, skip)` invokes the graph with `{"max_concurrency": run["concurrency"]}`.
- **`work_claim`** calls `harness.work(claim_id, run_id, keep_waiting)`, the only place the dispatcher touches the claim agent. If the claim went back to the queue (status `waiting` after a counted failure) and this was its first try in the dispatch, it returns a `Command` with its result and a `Send` for one more try; the backend's second counted failure leaves it for a handler as today.
- **Retries:** `RetryPolicy(retry_on=(ModelRateLimitError, ModelTimeoutError))` on `work_claim`, with backoff constants the tests set to zero. `harness.work` lets those two errors through without releasing the claim, so a retry finds the claim in progress and carries it on from its last saved step as the same attempt. The claim graph's own `RetryPolicy` on its `agent` node is unchanged and is tried first.
- **`error_handler`** on `work_claim` (LangGraph 1.2's per-node handler, which gets the failed job): the claim stays in progress for the next dispatch and the result says so. No error stops the dispatch.
- **`finish_run`**, added with `defer=True` so LangGraph runs it once after every claim, including those sent again, closes the run in the backend.
- The dispatcher saves no progress of its own; each claim saves its own, and the next dispatch carries on what a stopped one left in progress.

`harness.work(claim_id, run_id, keep_waiting)` replaces `work_claim`, `resume_claim`, `carry_on` and `RateLimitStop` as the harness's way in: it carries on a claim in progress (from its last step, or with the sign-off) or starts a waiting one on a new thread, records the work period, and returns one line. A rate limit or timeout propagates; any other error releases the claim and deletes its thread, as today. With `keep_waiting=False` (an evaluation), a claim that stops at `interrupt()` has its thread deleted, so a held copy's saved progress is cleared; the flag is about keeping a paused thread, not about claims, so the harness stays apart from the business (standard 12).

**The checkpointer:** `harness.pool()` is the process's one `psycopg_pool.ConnectionPool` (`max_size=4`, a long `timeout` so a claim agent waits for a connection rather than fails), opened once with `setup()`; each claim run gets its own `PostgresSaver(pool())`, because a saver holds a lock around every read and write and one saver would make 25 agents take turns. Without `DATABASE_URL`, every run shares the one `InMemorySaver`. The backend's engine gets a longer `pool_timeout` for the same reason, still at 4 connections.

Connections at most during a dispatch: backend 4 + the agent's service 4 + Supabase's own `pg_net` = 9, within 12. `uv run -m agent CLM-1001` (4 more) is not run during the live dispatch.

**What goes:** the queue agent (`create_agent`, `supervise`, `nudge`, `run_queue`, `finish_stopped`), its middleware (`RateLimitRetryMiddleware`, `backend_refusals`, `middleware()`), its tools and `RunContext` (`list_waiting_claims`, `update_todos`, `work_claim`, `finish_run`, `missed_claims`, `TodoItem`), `backend/instructions/queue.md`, the to-do list (the brief's `write_todos` is `update_todos` here: the `todos` column on `runs`, the `Todo` schema, the `update_todos` route, `TodoChip`, and its end-to-end test), and `uv run -m agent` with no claim id and `--limit`. `uv run -m agent CLM-1001` stays: it carries on claims in progress, then works one claim through `harness.work`, trying it once more if it goes back to the queue. Our to-dos were a column, not a table; `npm run seed` on Supabase drops the whole `undercover` schema, which removes it with everything else.

### 3. Runs: dispatches and evaluations

One `runs` table for both, rebuilt: `run_id`, `kind` (`dispatch` or `evaluation`), `concurrency`, `status` (`running`, `finished` or `stopped`), `eval_set` (`evaluation`, `held_out` or null), `tiny`, `model`, `reasoning_effort`, `started_at`, `finished_at`. A `run_claims` table lists each run's claims in order. The summary is never stored: it is built from the records each time the run is read.

- **Creating a dispatch** records its claims: every queue claim in progress or waiting, oldest submitted first (`submitted_on`, then queue position; the queue's own order isn't by date).
- **Reading a run** (`get_run`, `get_latest_dispatch`) returns the run, each of its claims with its status, decision, payout, first start in this run, time and model cost in this run, the run's model cost and time, and the summary: how many approved, declined and referred, each payout waiting for sign-off, each claim left for a handler or still in progress.
- `stop_runs` marks any running run as stopped; the service calls it when it starts.
- `get_run_settings` returns the most claim agents at once (25) and the default (3), so the dashboard copies no number (standard 9); `start_dispatch` and `start_evaluation` validate N with the same constants.

### 4. Starting a dispatch from the dashboard

- **The agent's service** (`agent/service.py`) gets two operations. Each answers 202 at once, or 409 while a dispatch or evaluation is running (a lock held for the run), then, in the background on a worker of its own, creates the run through the backend with the model and effort from `harness.model_settings()`, runs `dispatcher.dispatch` and, finally, calls `stop_runs` in case the dispatch ended with an error. On startup it calls `stop_runs`, then picks up signed-off claims as today. Resumes after a sign-off run on a separate worker, so a sign-off is still paid within seconds during a dispatch, and the service keeps the set of claims it is resuming, which a dispatch skips.

| Method and path | `operation_id` | What it does |
|---|---|---|
| `POST /dispatches` | `start_dispatch` | Takes `concurrency`. Starts a dispatch in the background; 409 while a run is going |
| `POST /evaluations` | `start_evaluation` | Takes `concurrency`, `eval_set`, `tiny`. Starts an evaluation in the background; 409 while a run is going |

- **The backend** reaches the service only through `backend/agent_service.py` (today's `backend/agent.py`, renamed as the brief names it), which gains `start_dispatch(n)` and `start_evaluation(n, eval_set, tiny)`. These are the only calls that report failure: the service's 409 comes back as a 409, and a service that can't be reached comes back as a 503, "The agent's service is not running". The backend writes nothing before the call.

| Method and path | `operation_id` | What it does |
|---|---|---|
| `POST /api/dispatches/start` | `start_dispatch` | Asks the agent's service to start a dispatch with N claim agents |
| `POST /api/dispatches` | `create_dispatch` | Called by the service: creates the run and records its claims |
| `GET /api/dispatches/latest` | `get_latest_dispatch` | The latest dispatch with its claims and summary, or null |
| `GET /api/runs/settings` | `get_run_settings` | The most claim agents at once and the default |
| `GET /api/runs/{run_id}` | `get_run` | One run with its claims, cost, time and summary |
| `POST /api/runs/{run_id}/finish` | `finish_run` | Closes a run |
| `POST /api/runs/stop` | `stop_runs` | Marks any running run as stopped |

- **The dashboard:** the queue page's run panel has a start form (N from 1 to 25, 3 to start with, "Start dispatch"), shows a refusal or "The agent's service is not running" when the start fails, and shows the latest dispatch: each claim with its status, decision, payout and start time, linked to its page; the run's model cost and time; and, once finished, the summary. The instructions page shows only the claim agent's instructions.
- **End-to-end:** `e2e/agent.py`, the stand-in on port 8003, also records the starts it receives. `e2e/run.spec.ts` replaces the to-do test.

### 5. Evaluations

- **The answer key:** seeding also reads `data/evals/` (opened for this change only): `held_out_claims` holds the 25 held-out claims, out of the queue, and `answer_key` holds the handlers' decisions for both sets (`eval_set`, `claim_id`, `decision`, `payout`, `reason`, `tiny`). No claim operation reads either table, and the agent's `api.py` has no call that could.
- **Copies:** `create_evaluation` creates the run and a copy of each claim of the set (whole, or its five `tiny` claims): a new row in `claims` with a new id, such as `E7-CLM-1101`, written into its record too, `evaluation_id` set to the run and `copy_of` the original id, status `waiting`. The evaluation set copies the queue's records from the `claims` table, the held-out set from `held_out_claims`. The copies use the same claim operations as any claim, so the claim agent works them unchanged.
- **Kept apart:** `list_claims` (the queue and its counts) leaves copies out, so a dispatch never carries them on; `get_claim` returns `evaluation_id`, and the claim page shows no sign-off form for a copy; `sign_off` refuses a copy with a 409. An evaluation runs with `keep_waiting=False`, so an approval held for sign-off is finished and its saved progress cleared. An evaluation stopped partway shows as stopped.
- **Scoring** in the backend, from its own records: `backend/scoring.py`, pure functions like `payout.py`: the lab's `is_right` and `mistake_cost` (a wrongful approval costs its payout whether or not it was paid; a wrong amount on a right approval, the difference) and the run's measures. A copy with no decision (left for a handler, or still in progress) counts as a referral with a payout of 0.

| Method and path | `operation_id` | What it does |
|---|---|---|
| `POST /api/evaluations/start` | `start_evaluation` | Asks the agent's service to start an evaluation with N, the set and whether only its tiny claims |
| `POST /api/evaluations` | `create_evaluation` | Called by the service: creates the run and copies its claims |
| `GET /api/evaluations` | `list_evaluations` | Every evaluation, newest first, with its set, N, model, effort, status and measures |
| `GET /api/evaluations/{run_id}` | `get_evaluation` | One evaluation with each claim: the handler's decision and payout beside the agent's, its reasons, cost and time |

### 6. The scoreboard

`#/scoreboard`: a start form (the set, whole or `tiny`, N), then a table of evaluations newest first with `decision_accuracy`, `accuracy`, cost of mistakes, straight-through rate, model cost per claim, time per claim and the run's time, its set, N, model and effort, and "Stopped" for one that stopped. Each row opens `#/scoreboard/7`: the claims with the handler's decision and payout beside the agent's, the misses marked (Raspberry, the brand's alert color), each claim linked to its page.

## Modules

Checked against `docs/CODE_STANDARDS.md`. Arrows point from a module to what it depends on.

- `agent/`: `api.py` ← `tools.py` ← `harness.py` ← `dispatcher.py` ← `service.py`, and `harness.py` ← `__main__.py`. `harness.py` keeps the claim graph, the pool and savers, tracing, cost and time recording, and `work`; it loses the queue agent and becomes much shorter. `dispatcher.py` holds the dispatch graph and `dispatch()`. `service.py` only parses input, holds the lock and the workers, and calls the dispatcher and the harness. `tools.py` loses the queue agent's tools. `agent/tests/test_structure.py` allows `dispatcher.py` to import `api` and `harness`, and `service.py` to import `dispatcher`.
- `backend/`: `tables.py` (new tables, rebuilt `runs`, `claims` with `evaluation_id` and `copy_of`); `seed.py` (the held-out claims and the answer key); `scoring.py` (new); `agent_service.py` (renamed from `agent.py`); `routers/usage.py` (new); `routers/runs.py` (dispatches and shared run operations, without to-dos); `routers/evaluations.py` (new); `routers/claims.py` (copies out of the queue, sign-off refused on a copy); `routers/reference.py` (instructions: `claim` only); `schemas.py`; `db.py` (`pool_timeout`).
- `dashboard/src/`: `api.ts` (new types and calls); `RunPanel.tsx` (rewritten: start form, claims, cost, time, summary); `ConcurrencyInput.tsx` (new, shared by both start forms); `ScoreboardPage.tsx` and `EvaluationPage.tsx` (new); `App.tsx` (routes and the Scoreboard link); `ClaimPage.tsx` (no sign-off on a copy); `InstructionsPage.tsx`; `Chip.tsx` and `format.ts` (no to-do labels; seconds and percentages).
- `e2e/`: `agent.py` (records starts), `run.spec.ts` and `scoreboard.spec.ts` (new), `harness.spec.ts` (to-do test removed).

Not changed: the claim agent's graph, tools and instructions apart from cost, time and the default model; `docs/SPEC.md`'s Rules.

---

## Phase 1: The default model, and cost and time

The measurements first, on the agent as it is today (a queue run's id is passed as the run).

- `DEFAULT_MODEL` and `model_settings()`; `ClaimContext.run_id`; the `agent` node records each model call; `run_graph` records each work period; `langfuse_tags` on a claim in a run.
- `model_calls` and `work_periods` tables, `backend/routers/usage.py`, the two bodies in `schemas.py`, and `api.py` calls. The stub model's replies carry token usage and a cost.

Success criteria:

- [x] Test: with no `MODEL_NAME`, the model is `openai/gpt-6-luna` with reasoning effort `low` and `model_settings()` says so; with `MODEL_NAME` set, that model with no reasoning effort, recorded as `none`
- [x] Test: a stub claim agent worked in run 7 leaves one `model_calls` row per reply with its tokens, its cost and run 7; worked with no run, the rows have a null run
- [x] Test: a claim held for sign-off records one work period at the interrupt; after the sign-off (with the clock moved on an hour in between), the resume records a second period with no run, and the claim's total time leaves out the hour
- [x] Test: a failed attempt's model calls and work period are kept with their run after the claim is released
- [x] Tests: `record_model_call` and `record_work_period` on an unknown claim are a 404; a missing `run_id` is a 422 and a null one is accepted
- [x] Test: with Langfuse keys set (no network), a claim in run 7 has `langfuse_tags == ["run-7"]` and `langfuse_session_id` equal to its thread; with no run, no tags
- [x] With `.env` moved out of the way, `npm run check:python` passes with coverage at or above 80%
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: The dispatcher in place of the queue agent

The dispatch working the queue N claims at once, called from the tests; nothing starts it from the dashboard yet.

- `agent/dispatcher.py`; `harness.work`; the shared pool with a saver per claim run; the backend's `pool_timeout`.
- `runs` rebuilt with `run_claims`; `create_dispatch`, `get_run`, `get_latest_dispatch`, `finish_run`, `stop_runs`; the summary built from the records.
- The queue agent, its middleware and tools, `queue.md`, the to-do list and `uv run -m agent` without a claim id removed; `__main__.py` and `service.py` moved onto `harness.work`; `test_structure.py` updated.
- Until phase 3 the run panel shows the latest dispatch's claims in place of the to-dos.

Success criteria (every test on a stub model and an `InMemorySaver`):

- [x] Test: a dispatch at N=3 over 8 claims, with `harness.work` replaced by a stand-in that sleeps and counts, never has more than 3 claims at once and works all 8; at N=8 all 8 overlap
- [x] Test: `create_dispatch` records every claim in progress and every waiting claim, oldest submitted first, and leaves out decided, held and left-for-a-handler claims; `list_claims` drops a claim in `skip`
- [x] Test: a claim whose stub raises `ModelRateLimitError` more times than the claim graph's own retries, after two tool calls, is carried on by the worker's retry on the same thread from its last step, with `attempts` 0 and one decision; the same with `ModelTimeoutError`
- [x] Test: a claim whose rate limits outlast the worker's retries stays `in_progress` with its thread, the dispatch's other claims are decided, and the run is finished; the next dispatch carries it on as the same attempt
- [x] Test: a claim that fails once with another error goes back to the queue and is decided by the same dispatch on a new thread with `attempts` 1; one that fails twice is left for a handler and the dispatch finishes
- [x] Test: no claim is decided or paid twice across a retry (one decision row, one payment row)
- [x] Test: the run's summary counts approved, declined and referred claims, lists the payout held for sign-off and the claims left for a handler or still in progress, all from the records
- [x] Test: two claim runs get different `PostgresSaver`s on one pool (pool built, not connected) with `max_size` 4; without `DATABASE_URL` they share one `InMemorySaver`
- [x] Test: `uv run -m agent CLM-1001` carries on claims in progress, then works the claim; `uv run -m agent` with no claim id is an error
- [x] `grep` finds no `create_agent`, `update_todos`, `todos`, `queue.md`, `RunContext` or `RateLimitStop` in `agent/`, `backend/` or `dashboard/src/`
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: Starting a dispatch from the dashboard

A handler starts a dispatch and watches it on the queue page.

- The service's `start_dispatch` with the run lock, the background worker, `stop_runs` on startup and the set of claims it is resuming; `backend/agent_service.py`; the backend's `start_dispatch` and `get_run_settings`.
- The run panel's start form, claims, cost, time and summary; the instructions page with the claim agent's instructions only; `e2e/agent.py` recording starts; `e2e/run.spec.ts`.

Success criteria:

- [x] Tests (FastAPI `TestClient`, stub model): `POST /dispatches` returns 202 at once and the dispatch works the queue to the end; a second start while it runs is a 409 and starts nothing; after the run, a start is accepted again
- [x] Test: starting the service marks a running run as stopped, then picks up a signed-off claim
- [x] Test: a dispatch skips a claim the service is resuming after a sign-off, and that claim is paid once
- [x] Tests: the backend's `start_dispatch` passes N to the service (stubbed) and writes nothing; the service's 409 comes back as a 409; an unreachable service is a 503 with "The agent's service is not running"; N of 0 or 26 is a 422
- [x] Every new operation in the backend and the service has an `operation_id`, a one-line docstring and no optional inputs
- [x] Vitest: the start form defaults to 3 and allows 1 to 25 from `get_run_settings`; a refusal and a stopped service are shown; the panel lists the dispatch's claims with status and start time, the cost and the time, and the summary once finished; the instructions page shows only "Working a claim"
- [x] Playwright: starting a dispatch at N=5 on the queue page reaches the stand-in on port 8003 with `concurrency` 5; a dispatch played out through the API (create, start claims, record decisions, finish) shows its claims and its summary in the panel
- [x] `npm run dev` starts the three parts as before, every script still a `uv run` command or a `.mjs` file, so it works on Windows
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: Evaluations

Copies of a labelled set worked through the same dispatcher and scored by the backend.

- `held_out_claims` and `answer_key` seeded from `data/evals/`; `evaluation_id` and `copy_of` on `claims`; `create_evaluation`, `list_evaluations`, `get_evaluation`; `backend/scoring.py`; the backend's `start_evaluation` and the service's.
- Copies kept out of the queue, `sign_off` refused on a copy, `keep_waiting=False` for an evaluation.

Success criteria:

- [x] Test: seeding stores 25 held-out claims, none in the queue, and 50 answers, five `tiny` in each set; reseeding empties the evaluations and the runs
- [x] Test: an evaluation of the evaluation set on a stub model leaves `list_claims` exactly as it was (statuses, attempts, decisions), and its 25 copies are new ids with `evaluation_id` set and the new id in their records
- [x] Test: in an evaluation, an approval over the limit counts as finished, its thread is gone from the checkpointer, and a later dispatch doesn't carry it on
- [x] Test: `get_claim` on a copy has every field of the claim and nothing from the answer key (no handler's decision, payout, reason or `tiny`)
- [x] Test: `sign_off` on a copy held for sign-off is a 409 and changes nothing
- [x] Test: the measures of a five-claim evaluation, played out through the API with a right approval, a wrong amount, a wrongful decline, a wrongful approval and a claim left undecided, match ones worked out by hand in the test: `decision_accuracy`, `accuracy`, cost of mistakes, straight-through rate, cost and time per claim, and the run's time
- [x] Test: the service's `POST /evaluations` with the held-out set, `tiny`, N=5 works five copies; while it runs, a dispatch start is a 409
- [x] Test: an evaluation stopped partway shows as stopped in `list_evaluations`
- [x] With `.env` moved out of the way, `npm run check:python` passes with coverage at or above 80%
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 5: The scoreboard

- `ScoreboardPage.tsx` with its start form and the list of evaluations; `EvaluationPage.tsx`; the Scoreboard link; no sign-off form on a copy's claim page; `e2e/scoreboard.spec.ts`.

Success criteria:

- [x] Vitest: the scoreboard lists evaluations newest first with every measure and "Stopped" for a stopped one; the start form sends the set, `tiny` and N; an evaluation's page shows the handler's and the agent's decisions and payouts side by side, the misses marked, each claim linked to its page
- [x] Vitest: a copy's claim page held for sign-off has no sign-off form
- [x] Playwright: starting an evaluation on the scoreboard reaches the stand-in on port 8003 with N, the set and `tiny`; an evaluation played out through the API appears on the scoreboard with its measures, opens to its claims, and a claim's link opens its page
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 6: Checked live, and the documents

On Supabase, with `npm run dev` and the free model in this machine's `.env` (the student's choice; the brief names the default model). One `npm run seed` first, then only these runs. The browser steps use Claude in Chrome.

- [x] Start a dispatch at N=3 on the queue page; partway, `kill -9 $(lsof -ti tcp:8002)` (uvicorn's reloader and its worker), which makes `npm run dev` stop the others; start `npm run dev` again; the dispatch shows as stopped (done after a second `npm run seed`: the first N=3 dispatch finished before the stop; see `docs/STATUS.md`)
- [x] A dispatch at N=25 carries on the claims left in progress with the same threads and attempts, and works the rest 25 at once, as the claims' start times show; its run takes well under the sum of its claims' times
- [x] Claims worked from the start take about as long as at N=3; if slower, report where the time goes (with `MODEL_REQUESTS_PER_MINUTE=18`, 25 agents share one rate limiter, so this is expected to show as waiting on the limiter, not on connections), keeping to 4 connections a process
- [x] Claims held for sign-off wait; a sign-off on the dashboard is still paid within five seconds
- [x] No claim fails for want of a database connection, and during the dispatch `SELECT count(*) FROM pg_stat_activity WHERE usename = 'postgres'` through the Supabase MCP server stays at or below 12
- [x] An evaluation of the evaluation set at N=25 and one of the held-out set's five `tiny` claims at N=5 appear on the scoreboard with every measure, and the queue page's counts are the same before and after them
- [x] Through Langfuse's API, the claims of the N=25 dispatch are found together by its tag `run-<id>`
- [x] `docs/SPEC.md`'s sections on working the queue and on what the team needs to see describe the dispatcher, the run panel and the scoreboard; its Rules are unchanged
- [x] `docs/TECH_STACK.md` (the dispatcher, the pool and savers, cost and time, evaluations, GPT-6 Luna), `docs/PROCESS.md` (dispatches and evaluations replace the capped runs for live checks), `docs/CODE_STANDARDS.md` (rule 7 with `dispatcher.py`, rule 10 with `Send`, `max_concurrency`, `RetryPolicy` and `error_handler` in place of the queue agent's middleware, rule 13 with "choosing the next claim is code") and `docs/STATUS.md` (what's built, how to run it, what was checked live and what wasn't: the default model) describe the product as it now is
- [x] With `.env` moved out of the way, `npm run check` passes; the whole change is reviewed once more against `docs/CODE_STANDARDS.md`
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`
