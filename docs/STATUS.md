# Status

The claims pilot from `docs/SPEC.md` is built, to the plan in `docs/PLAN.md`. The agent's harness from `docs/HARNESS.md` is built on top of it, to the plan in `docs/PLAN_HARNESS.md`. Durable state from `docs/DURABLE.md` is built on top of that, to the plan in `docs/PLAN_DURABLE.md`: the payout rules in the backend, tracing in Langfuse, the records on Supabase, a claim agent that waits for a sign-off and carries on after a restart, and nothing decided or paid twice.

The swarm from `docs/SWARM.md` is being built, to the plan in `docs/PLAN_SWARM.md`. Done so far: phase 1, GPT-6 Luna by default and the cost and time of every claim (`model_calls` and `work_periods`, recorded with their run); phase 2, the dispatcher (`agent/dispatcher.py`) in place of the queue agent, with `harness.work` as the one way into the claim agent, a saver per claim run on one pool of 4 connections, and dispatches as runs with their claims and a summary built from the records. Phase 3, starting a dispatch from the queue page (the agent's service runs one dispatch or evaluation at a time and refuses a second with a 409; the backend reaches it through `backend/agent_service.py`). Phase 4, evaluations: seeding stores the held-out claims and the answer key apart from the queue, an evaluation works copies (such as `E7-CLM-1101`) through the same dispatcher, and `backend/scoring.py` scores them. Phase 5, the scoreboard (`#/scoreboard` and `#/scoreboard/7`) and no sign-off form on a copy. The queue agent, its to-do list and `uv run -m agent` without a claim id are gone; the sections below still describe them until phase 6.

## Built

- `backend/`: FastAPI on SQLAlchemy Core. With `DATABASE_URL` in its environment it uses that Supabase database through the session pooler, with every table in the `undercover` schema and at most 4 connections; otherwise SQLite at `UNDERCOVER_DB` or `backend/undercover.db`. The tests always use SQLite. Every table is defined once in `tables.py`, the database is created and filled from `data/` on first use by `seed.py` (never from `data/evals/` or `data/security/`), and `db.py` holds the engine, reseeding and the request dependency. `main.py` puts the app together from a router per resource in `backend/routers/`: `claims.py`, `documents.py`, `payouts.py`, `reference.py` and `runs.py`. Request bodies are in `schemas.py`.
  - Read operations for the queue, claims, policies, claim history (without personal details), plans, the agent's two sets of instructions and the handlers.
  - The policy wording and the claims manual, stored by section: each document's contents, one section, and a keyword search across both.
  - The payout rules (`payout.py`, from the team's experiment) and `work_out_payout`, which works out a claim's payout step by step from its policy, the plans and the approval limit and meal allowance in `data/company.json`, and says whether it needs a sign-off.
  - The claim lifecycle: waiting, in progress, waiting for sign-off, decided, and left for a handler. A claim is started on a thread of the agent's, which the backend keeps. An approval stays in progress until it is paid. A payout over the $1,000 limit cannot be paid until a handler signs off, whatever the agent does. A sign-off records the handler and the time, puts the claim back in progress and, once saved, tells the agent's service (`agent.py`, at `UNDERCOVER_AGENT` or `http://127.0.0.1:8002`) without waiting; the sign-off stands if the agent can't be reached. The payment records who signed off and when. A repeat of a decision or payment already recorded returns the claim; a different one is refused. A release puts a claim with no decision back in the queue and counts the attempt; the second counted failure leaves it for a handler.
  - Runs: each run's cap, its to-do list, its status and its summary. The latest run is `null` before the first.
- `backend/instructions/`: `queue.md` for running the queue and `claim.md` for working a claim, each a goal rather than a script. The claim agent works out payouts with `work_out_payout` and records the decision; it doesn't pay.
- `agent/`: the UnderCover Agent, in five modules that depend in one direction.
  - `api.py`: every call to the backend, with its address in one place. A refusal raises `Refused` with the backend's reason.
  - `tools.py`: every tool. The claim agent's tools get their claim from `ClaimContext`; `record_decision` also updates the graph's state with the backend's status. The queue agent's tools share the run through `RunContext`.
  - `harness.py`: the claim agent is a LangGraph `StateGraph`: an agent node (retries as `RetryPolicy`, a longer backoff for rate limits, at most 30 model calls), a `ToolNode` that shows backend refusals to the model, a `sign_off` node that waits with `interrupt()` when the backend holds a payout, and a `pay` node for every approval. Progress is saved after every step by LangGraph's Postgres checkpointer in the `undercover` schema (`durability="sync"`, at most 2 connections per process), or in memory without `DATABASE_URL`. `work_claim` starts a claim on a new thread; a claim that fails with an error is released and its thread deleted, so it starts afresh. `resume_claim` carries on with a claim in progress from its last step, or with the sign-off, without counting an attempt. `run_queue` first carries on with every claim in progress and closes a run that was stopped, then runs the queue agent (still `create_agent` with its middleware). Each claim's thread is traced in Langfuse as one session, every run of it a trace of its own, when the Langfuse keys are set.
  - `__main__.py`: the command line, which loads `.env`.
  - `service.py`: the agent's service, which the backend calls after a sign-off. It works one claim at a time and, on startup, carries on with any claim signed off while it was down.
- `dashboard/`: React and Vite in the UnderCover brand, light and dark.
  - `#/`: a card per status with its count of claims, the current or last run with its to-do list and summary, and the queue, refreshed every two seconds.
  - `#/claims/CLM-1001`: the claim in full with its decision, reasons, section, who signed off and when, and the payment, what the agent read, how many times it failed, and its activity step by step, refreshed while it works. A claim waiting for sign-off has a panel where a handler signs off; the agent then pays it.
  - `#/instructions`: both sets of instructions, read only.
- `agent/tests/test_structure.py` and `dashboard/src/structure.test.ts` check that only the `api` modules call the backend and that the agent's modules depend in one direction.
- `e2e/`: Playwright tests of the queue, a decided claim, a sign-off that reaches the agent's service (a stand-in on port 8003, `e2e/agent.py`), the instructions page, the run's to-do list, the sections read and a claim left for a handler. They run their own backend on port 8100 with a fresh SQLite database and the dashboard on port 5174.

## Run it

- `uv sync` and `npm install` install everything. Put `OPENROUTER_API_KEY`, the Langfuse keys (`LANGFUSE_SECRET_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_BASE_URL`) and `DATABASE_URL` (Supabase's session pooler) in `.env`.
- `npm run seed` reseeds the database in `DATABASE_URL`, the agent's saved progress included. Stop `npm run dev` and any agent run first. Run it once before the first `npm run dev` on a new Supabase project.
- `npm run dev` starts the backend on port 8000, the agent's service on port 8002 and the dashboard on http://localhost:5173, passing them `.env`.
- With `npm run dev` running:
  - `uv run -m agent` carries on with any claim stopped or signed off while the agent was away, then works the whole queue in one run.
  - `uv run -m agent --limit 5` caps the run at five claims and leaves the rest waiting.
  - `uv run -m agent CLM-1001` carries on with stopped claims, then works one claim, trying it a second time if it fails once.
- The agent uses `openai/gpt-6-luna` with low reasoning effort, or the model in `MODEL_NAME`, such as `openrouter/free`. `.env` wins over the shell, so change the model there. For a rate-limited model, set `MODEL_REQUESTS_PER_MINUTE`, such as `18` for `openrouter/free`.
- `npm run check` runs every check. It needs no `.env`, Supabase, Langfuse or OpenRouter.

## Checked live

On Supabase, with `openrouter/free` and `MODEL_REQUESTS_PER_MINUTE=18` from this machine's `.env`, each run after `npm run seed`:

- `uv run -m agent --limit 5` worked five claims: CLM-1001 $420.00, CLM-1002 $580.00, CLM-1004 $186.00 and CLM-1005 $243.00 approved and paid, and CLM-1003 approved for $3,750.00 and held for sign-off. Signed off on the dashboard, it was paid by the agent's service with the handler and the time.
- A run killed (SIGTERM) after CLM-1001's first eight tool calls left it in progress with eight checkpoints. The next run carried on with the same thread (`CLM-1001-de060ca1`) from its ninth step, attempts still 0, and paid it: one decision and one payment. It closed the killed run with "Stopped before it finished; finished by run 2."
- During the runs, `pg_stat_activity` showed at most 11 connections whose user is postgres, including one of Supabase's own (`pg_net`), before the agent's pool was cut from 4 to 2 connections, and 10 after.
- Through Langfuse's v2 observations API (Langfuse Cloud removed the v3 traces API on 2026-11-16), the held claim's session `CLM-1003-74f0e232` has a trace from before the sign-off (15:31:21) and one from after it (15:33:44).
- After the backend's claim query was cut to one round trip, a sign-off on the dashboard (15:36:59) was paid by the agent at 15:37:02, and the claim page, which refreshes every two seconds, showed it as paid with the handler and the time.

What the live runs found and fixed:

- A claim worked inside the queue agent's tool inherited the queue agent's trace, so its session had only the work after a sign-off. Each claim's run now starts a trace of its own.
- The first sign-off took 6 seconds to be paid: the service opened its checkpointer on first use, and each claim read took four round trips to Supabase. The service now opens the checkpointer at startup, a claim is read in one query, and the pool no longer pings before each use.

## Review of the harness code

A review (`docs/HUMAN_REVIEW_HARNESS.md`) found the agent unfit for a PR: URL strings across modules, two ways to call the backend, modules reaching into each other, the harness mixed with UnderCover's rules, and instructions written as scripts. The agent was restructured into `api.py`, `tools.py` and `harness.py`, the backend split into routers, and the instructions rewritten as goals. `docs/CODE_STANDARDS.md` and `docs/PROCESS.md` now cover structure and a design review of every phase.

## Not yet checked

- A live run on the default model, `openai/gpt-6-luna`: this machine's `.env` sets `MODEL_NAME` to a free model, which overrides it.
- A real Ctrl-C in a terminal: the live stop was a SIGTERM, since a background process ignores SIGINT. The tests cover `KeyboardInterrupt`.
- The agent's accuracy against the handlers' decisions.
