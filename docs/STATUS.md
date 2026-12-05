# Status

The claims pilot from `docs/SPEC.md` is built, to the plan in `docs/PLAN.md`. The agent's harness from `docs/HARNESS.md` is built on top of it (`docs/PLAN_HARNESS.md`), then durable state from `docs/DURABLE.md` (`docs/PLAN_DURABLE.md`). The swarm from `docs/SWARM.md` is built on top of that, to the plan in `docs/PLAN_SWARM.md`: a dispatcher with no model in place of the queue agent, working up to N claims at once; dispatches started from the dashboard with a summary built from the records; the cost and time of every claim; evaluations on the two labelled sets and a scoreboard; each run's claims tagged in Langfuse; and GPT-6 Luna by default.

## In progress: the improver (`docs/IMPROVE.md`, `docs/PLAN_IMPROVE.md`)

- Phase 1 done. `agent/connections.py` holds the model on OpenRouter, the Postgres pool and savers and Langfuse tracing; no reasoning effort is recorded as `default`. Handlers sign in through Supabase Auth: `backend/auth.py` checks the token against the project's public keys (`SignedIn`, `Approver`), `GET /api/me` gives the signed-in handler, and starting a dispatch or an evaluation needs a signed-in handler and a sign-off one who can sign off over the limit, recorded as the signed-in handler. Only Dana Whitfield can sign off over the limit. The dashboard has a sign-in page, the handler and "Sign out" in the header, and `dashboard/src/auth.ts` as its one way to Supabase. The end-to-end tests sign in through a stand-in for Supabase Auth on port 8004 (`e2e/auth.py`). `npm run dev` reads `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` from `.env`.
- Phase 2 done. The claim agent's configuration is in versions (`versions`, seeded at version 1 from `backend/instructions/claim.md` with `openai/gpt-6-luna` at `low`), and the improver's recipe too (`recipes`, version 1 from `backend/instructions/recipe.md`, the lab's). Every run records its version; the dispatcher sends the run's version (`GET /api/configuration/versions/{n}/agent`) with each claim, and a claim worked outside a run uses the current one. `backend/diffs.py` works out diffs with `difflib`. The platform's settings (`data/improvement.json` and the approval limit from `data/company.json`) are the `platform` setting, read through `backend/business_settings.py`, changed with `POST /api/settings` by a handler who can sign off over the limit, and every change recorded. Each decision records the approval limit it was made under. `data/models.json` lists the models allowed. The dashboard has a Configuration page in place of the Instructions page, and a Settings page with the appearance switch (light, dark or the computer's, kept in the browser).
- Phase 3 done. `backend/judge.py` is the judge: Jev (`typesafe/jev-1.13`) through OpenRouter's Decisions endpoint at `JUDGE_URL` (default `https://openrouter.ai`), 10 seconds a call with no retries. Finishing an evaluation grades its claims all at once into `grades`; an undecided claim is an F without a call, and a claim the judge can't grade is left out of the average. The judge is called whenever `OPENROUTER_API_KEY` is set, even with a free `MODEL_NAME`. The scoreboard shows the average grade and the judge's cost, and an evaluation's page each claim's letter and score with "Same grounds" and "Same section". The end-to-end tests grade through a stand-in on port 8005 (`e2e/judge.py`).

## Built

- `backend/`: FastAPI on SQLAlchemy Core. With `DATABASE_URL` in its environment it uses that Supabase database through the session pooler, with every table in the `undercover` schema and at most 4 connections, where a request waits for a free one; otherwise SQLite at `UNDERCOVER_DB` or `backend/undercover.db`. The tests always use SQLite. Every table is defined once in `tables.py`. The database is created and filled on first use by `seed.py`, from `data/` and, for the held-out claims and the answer key only, from `data/evals/`. `db.py` holds the engine, reseeding and the request dependency. `main.py` puts the app together from a router per resource in `backend/routers/`: `claims.py`, `documents.py`, `evaluations.py`, `payouts.py`, `reference.py`, `runs.py` and `usage.py`. Request bodies are in `schemas.py`.
  - Read operations for the queue, claims, policies, claim history (without personal details), plans, the claim agent's instructions and the handlers.
  - The policy wording and the claims manual, stored by section: each document's contents, one section, and a keyword search across both.
  - The payout rules (`payout.py`) and `work_out_payout`.
  - The claim lifecycle: waiting, in progress, waiting for sign-off, decided, and left for a handler. A payout over the $1,000 limit can't be paid until a handler signs off. A sign-off tells the agent's service without waiting, and stands if the service can't be reached. A repeat of a decision or payment already recorded returns the claim; a different one is refused. A release puts a claim with no decision back in the queue and counts the attempt; the second leaves it for a handler.
  - Cost and time (`usage.py`): each model call's tokens and cost, and each stretch of the agent's work on a claim, recorded with its run or with none.
  - Runs (`runs.py`, with `run_records.py`): a dispatch records every queue claim in progress or waiting, oldest submitted first. A run reads back with each claim's status, decision, first start, time and model cost in that run; the run's cost and time (first start to last finish); and a summary built from the records. `stop_runs` marks running runs as stopped. `get_run_settings` gives the dashboard the limit of 25 claim agents and the default of 3.
  - Evaluations (`evaluations.py`, scored by `scoring.py`): an evaluation copies a labelled set's claims, whole or its five `tiny` claims, as new claims such as `E7-CLM-1101`. The copies are left out of the queue and of dispatches, and a sign-off on one is refused. Each evaluation is scored against the answer key with the labs' measures. Nothing the agent can call reads the answer key.
  - `agent_service.py`: the one way to the agent's service, at `UNDERCOVER_AGENT` or `http://127.0.0.1:8002`. It starts dispatches and evaluations: the service's 409 comes back as a 409, and a service that isn't running is a 503, "The agent's service is not running". It also resumes a claim after a sign-off.
- `backend/instructions/claim.md`: the claim agent's instructions, a goal rather than a script.
- `agent/`: the UnderCover Agent, in six modules that depend in one direction.
  - `api.py`: every call to the backend.
  - `tools.py`: the claim agent's tools, which get their claim and run from `ClaimContext`.
  - `harness.py`: the claim agent, a LangGraph `StateGraph` with retries as `RetryPolicy`, a `ToolNode` that shows refusals to the model, a `sign_off` node that waits with `interrupt()`, and a `pay` node. The agent node records each model call's tokens and cost; each run of a claim's thread is one work period. Progress is saved after every step: each claim run gets its own `PostgresSaver` on one shared pool of 4 connections, or one in-memory saver without `DATABASE_URL`. `work(claim_id, run_id, keep_waiting)` is the only way into the claim agent. It carries on a claim in progress or starts a waiting one. It lets rate limits and timeouts through without settling the claim, and releases the claim on any other error. With `keep_waiting=False`, it clears a thread that stopped to wait for a sign-off. Each claim's thread is a Langfuse session, tagged `run-<id>` when it works in a run. The model is `openai/gpt-6-luna` with low reasoning effort, or `MODEL_NAME` with none.
  - `dispatcher.py`: a LangGraph graph with no model. `list_claims` reads the run's claims, `fan_out` sends one `Send` per claim, and `max_concurrency` sets N. `work_claim` calls `harness.work` and tries a claim once more if it went back to the queue. A `RetryPolicy` covers rate limits and timeouts, an `error_handler` leaves a claim in progress when they run out, and a deferred `finish_run` closes the run. An evaluation runs with `keep_waiting=False`.
  - `__main__.py`: `uv run -m agent CLM-1001`.
  - `service.py`: the agent's service. It starts dispatches and evaluations on one worker, refusing a second while one runs, and resumes signed-off claims on another worker, which a dispatch skips. On startup it marks any running run as stopped and picks up claims signed off while it was down.
- `dashboard/`: React and Vite in the UnderCover brand, light and dark.
  - `#/`: a card per status, the dispatch panel (start form with N, the latest dispatch's claims, cost and time, and the summary once finished), and the queue.
  - `#/claims/CLM-1001`: the claim in full, with its decision, payment, what the agent read and its activity. A held claim has the sign-off panel. An evaluation's copy has no sign-off panel; it links to its evaluation instead.
  - `#/scoreboard`: a start form (set, tiny, N) and every evaluation, newest first, with its measures; `#/scoreboard/7`: the claims with the handler's decision beside the agent's, the misses marked.
  - `#/instructions`: the claim agent's instructions, read only.
- `e2e/`: Playwright tests of the queue, a decided claim, a sign-off, the instructions, the sections read, a claim left for a handler, starting a dispatch and an evaluation (reaching a stand-in for the agent's service on port 8003), and a dispatch and an evaluation played out through the API.

## Run it

- `uv sync` and `npm install` install everything. Put `OPENROUTER_API_KEY`, the Langfuse keys and `DATABASE_URL` in `.env`.
- `npm run seed` reseeds the database in `DATABASE_URL`, the agent's saved progress, runs and evaluations included. Stop `npm run dev` first.
- `npm run dev` starts the backend on port 8000, the agent's service on port 8002 and the dashboard on http://localhost:5173.
- Start a dispatch on the queue page, or an evaluation on the Scoreboard page. `uv run -m agent CLM-1001` works one claim from the command line, after carrying on any claim in progress.
- The agent uses `openai/gpt-6-luna` with low reasoning effort, or the model in `MODEL_NAME`. For a rate-limited model, set `MODEL_REQUESTS_PER_MINUTE`, such as `18`.
- `npm run check` runs every check. It needs no `.env`, Supabase, Langfuse or OpenRouter.

## Checked live

On Supabase with the free model in this machine's `.env` (`nvidia/nemotron-3.5-super-vl:free`, `MODEL_REQUESTS_PER_MINUTE=18`), so every model cost was $0.00 and the effort `none`. The browser steps used Claude in Chrome.

- **A dispatch at N=3, the whole queue:** 25 claims in 779 s. Each claim took 49 to 153 s, 87 s on average. 16 were approved, 5 declined and 4 referred, and 3 payouts were held for sign-off. This was meant to be stopped partway, but a bug in my wait loop let it finish. To get waiting claims back, the database was reseeded a second time, against the brief's "reseed once".
- **Stopped partway:** after the reseed, a dispatch at N=3 was stopped with `kill -9` on the service's process on port 8002, with 2 claims done and 3 in progress. `npm run dev` stopped the others, and run 1 showed as stopped after the restart.
- **A dispatch at N=25:** it carried on the 3 claims in progress first, on their own threads with attempts still 0. CLM-1011 resumed after its 14th tool call. It started all 23 claims within 7.2 s. The run took 588 s, against 10,154 s of claim time added up. 14 were approved, 6 declined and 3 referred, with 2 payouts held for sign-off.
- **Where the time goes:** at N=25, claims worked from the start took 307 to 581 s, 449 s on average, against 87 s at N=3. The dispatch made 164 model calls in 574 s, about 17 a minute, which is the shared limit of 18 a minute. So the extra time is spent waiting on the model's rate limit, not on connections. There were no connection errors, and `pg_stat_activity`, sampled three times, showed at most 9 connections whose user is postgres (7 at N=3).
- **A sign-off during the N=25 dispatch:** CLM-1008 was signed off on the dashboard at 17:09:13 and paid at 17:09:15.
- **Evaluation 3** (the evaluation set, N=25): decision accuracy 80%, accuracy 76%, cost of mistakes $2,257.00, straight through 96%, 434 s per claim, and 567 s for the run. Four of its five wrong decisions were approvals where the handler referred. Its 3 copies held for sign-off have no checkpoints left; the queue's held claims keep theirs.
- **Evaluation 4** (the held-out set's 5 tiny claims, N=5): decision accuracy 100%, accuracy 100%, $0.00 cost of mistakes, straight through 80%, 116 s per claim, and 140 s for the run.
- **The queue was untouched by the evaluations:** before and after, it held 25 claims, 23 decided and 2 waiting for sign-off.
- **Langfuse:** the v2 metrics API, filtered on the trace tag `run-2`, finds exactly the N=25 dispatch's 23 claim sessions, and a made-up tag finds none. Langfuse Cloud removed the v3 traces API, and the v2 observations API ignores a `tags` filter.

What the build and the live runs found:

- LangGraph 1.2.12 raised an exception again after the node's `error_handler` had already handled it, when tasks ran in parallel. It is fixed in 1.2.25, so `pyproject.toml` now asks for `langgraph>=1.2.25`.
- Two first requests at once could both try to create the tables. Building the engine now holds a lock.
- Run ids start over after a reseed, so the tag `run-1` also matches the run 1 from before a reseed.
- `kill -9` skips recording the interrupted work period, so a stopped claim's time in that period is lost. Its model calls are kept.
- Not fixed: when `npm run dev` stops on Supabase, the backend's uvicorn reloader stays alive holding port 8000 after its worker exits. It needs `kill -9` before `npm run dev` will start again. On its own, or on SQLite, it exits cleanly. The dev script is unchanged in this build.

## Not yet checked

- A live run on the default model, `openai/gpt-6-luna`: this machine's `.env` sets `MODEL_NAME` to a free model, so the cost per claim and the effort `low` weren't checked live.
- The live checks on Windows.
