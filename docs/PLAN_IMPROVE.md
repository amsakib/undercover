# Plan: an improver for the claim agent, and handlers who sign in

The brief in `docs/IMPROVE.md`: the claim agent's configuration kept in versions; a judge that grades each explanation against the handler's reason; an improver agent that proposes new versions and new recipes, run from the dashboard in rounds within a spending limit, with a handler approving every change and code keeping or rolling back each version on the held-out set; handlers who sign in through Supabase Auth; a Settings page; and a dashboard that looks and works like enterprise software. Built on the product as `docs/STATUS.md` describes it, with the stack in `docs/TECH_STACK.md`.

SIDENOTE (from the brief): For consistency with the course, please read `labs/week2day5.ipynb` and build the judge, the configuration's versions and the improver in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

How this plan follows the lab, and where the brief wins:

- **Like the lab:** the judge is Jev (`typesafe/jev-1.13`) through `OpenRouter().alpha.decisions.create` with the lab's `RUBRIC` (F, C, B, A in that order) and its three questions, `grade` (a `score` question), `same_grounds` and `same_section` (`noul` questions); the grade is Jev's `score` and the letter is the level with the highest probability. A version is the lab's `{"instructions", "model", "reasoning_effort"}`. The rule is the lab's `compare` and `keep_or_roll_back`: accuracy and the grade compared as differences, cost and time as fractions of the old value, the objectives checked first, then "got worse", then "no score improved". The objectives, noise and tolerance start at the lab's values (`OBJECTIVES`, `NOISE`, `TOLERANCE`), the spending limit at the lab's `BUDGET` of $0.50, and the models allowed are the lab's three. The improver is a LangChain `create_agent` on GPT-6 Luna at medium effort with the lab's four tools under their lab names, `HumanInTheLoopMiddleware` on `propose_change` and `propose_recipe` with approve and reject, resumed with `Command(resume={"decisions": [...]})`. Its view is the lab's `read_results`: the current version, its averaged scores on both sets, the wrong claims and the five right ones with the lowest grades beside the handlers' reasons, the earlier rounds, the objectives, noise, tolerance, rule, what's left to spend and the models allowed. The first recipe is the lab's `RECIPE`. Diffs come from `difflib`, as in `show_changed_lines`. Each round's traces go in one Langfuse session.
- **Where the brief differs, the brief wins:** everything the lab keeps in Python lists (versions, recipes, rounds, the scoreboard, spending) is a record owned by the backend. The judge runs in the backend, which holds the handlers' reasons, not beside the agent; it times out after 10 seconds with no retries, an undecided claim gets an F without a call, and a claim it can't grade is left out of the average. `propose_change` and `propose_recipe` save nothing themselves: the run pauses before them, a handler decides on the dashboard, and only an approval creates a version or a recipe. A version is the current one only once it is kept. The improver's checkpointer is a `PostgresSaver` on Supabase, not `InMemorySaver`, so a round waiting for approval survives a restart. The spending limit covers each round, the first evaluations, the judge and the improver's own calls included, and is enforced by the backend, not left to the tool. The claim agent works from its tools, the wording and the manual a section at a time, as today, not the whole wording in its prompt. The first evaluations (one on the evaluation set, two on the held-out set) are run by code before the improver starts, not by the student in cells.

The student's choices for this build (confirmed):

- **The model for the live runs: the free model.** `MODEL_NAME` stays set in `.env`, so the claim agent and the improver use the free model, which is then the only model allowed, at `default` and a price of 0. As the brief says for students on free models, a round needs far more requests than the free models allow in a day, so phase 7 checks everything but doesn't run the two rounds; `docs/STATUS.md` says so.
- **The judge is the one paid model.** In place of the brief's "the judge isn't called" with `MODEL_NAME` set, Jev is called whenever `OPENROUTER_API_KEY` is set, whatever `MODEL_NAME` says, so evaluations on the free model are still graded. Its cost (a fraction of a cent a claim) is recorded with each evaluation.
- **The browser checks** use Claude in Chrome, in place of the Playwright MCP server.

## Where the brief's notes don't match this build

The notes come from Ed's build; this build differs in places, so the plan follows their intent:

- The handlers' decisions are in `answer_key`, not `handler_decisions`, and it already holds `reason`. Seeding adds `reference`.
- The sign-off is `SignOff.tsx` and the `sign_off` operation (`POST /api/claims/{claim_id}/sign-off`), taking a `handler_id`. `data/handlers.json` already has each handler's email; the `handlers` table doesn't.
- The handler starts are `POST /api/dispatches/start` (`start_dispatch`) and `POST /api/evaluations/start` (`start_evaluation`). `POST /api/dispatches` and `POST /api/evaluations` are the service's own writes and stay open, with the rest of the service's writes, until Week 3.
- There is no `test_the_agent_cant_read_the_scoreboard` yet. Phase 4 adds it.
- `harness.model_settings()` records no reasoning effort as `none`; it becomes `default`.

## Approach

### 1. Fitting the agent to the standards first: `agent/connections.py`

`agent/harness.py` is 505 lines and does several jobs: it builds the model on OpenRouter, opens the Postgres pool and savers, sets up Langfuse tracing, and runs the claim graph. The improver needs the first three too. Rather than have the improver reach into the harness's helpers (standard 7), phase 1 moves them into `agent/connections.py`, the one way the agent's graphs reach OpenRouter, Supabase's checkpoints and Langfuse (standard 8):

- `chat_model(model, reasoning_effort)`: a `ChatOpenAI` on OpenRouter with the shared `InMemoryRateLimiter`. With `MODEL_NAME` set, that model at no reasoning effort wins, and `model_settings(model, reasoning_effort)` reports what is actually used, with no effort recorded as `default`.
- `pool()`, `checkpointer()` and `memory()`: unchanged, moved.
- `traced(session_id, tags)`: the Langfuse config, a session and a list of tags.

The harness keeps the claim graph, steps, cost and time and `work`. Nothing changes in how the claim agent behaves.

### 2. Sign-in

- **Supabase Auth, no sign-up.** The dashboard signs in with `@supabase/supabase-js`'s `signInWithPassword`, from `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`. `dashboard/src/auth.ts` is the dashboard's one way to Supabase (standard 8): it creates the client, signs in and out, and gives `api.ts` the session's access token. `api.ts` sends `Authorization: Bearer <token>` with every request.
- **The backend checks every handler action.** `backend/auth.py` builds one `PyJWKClient` on `{VITE_SUPABASE_URL}/auth/v1/.well-known/jwks.json` (the address read once from the environment), decodes the token with the audience `authenticated`, and finds the handler by the token's `email` in the `handlers` table, which gains an `email` column filled by seeding. Two FastAPI dependencies:
  - `SignedIn`: a valid token for a known handler, or a 401.
  - `Approver`: a signed-in handler who can sign off over the limit, or a 403 that says why: "Only a handler who can sign off payouts over the limit can do this".
- **Which routes need what:**

| Action | Operation | Needs |
|---|---|---|
| Start a dispatch | `start_dispatch` | `SignedIn` |
| Start an evaluation | `start_evaluation` | `SignedIn` |
| Sign off a payout over the limit | `sign_off` | `Approver` (the signed-in handler is recorded; the body goes) |
| Start or stop a round | `start_round`, `stop_round` | `Approver` |
| Approve or reject a proposal | `approve_proposal`, `reject_proposal` | `Approver` |
| Change the settings | `change_settings` | `Approver` |
| Who is signed in | `get_signed_in_handler` (`GET /api/me`) | `SignedIn` |

  The reads stay open to the dashboard, which only shows them once signed in; the service's writes (`/api/runs`, `/api/claims/...` lifecycle, `/api/rounds/...` records) stay open until Week 3 brings an API key.
- **The handlers:** `can_approve_over_limit` becomes `false` for Marcus Oyelaran and Priya Raman in `data/handlers.json`. Dana Whitfield stays the one handler who can sign off over the limit.
- **The dashboard:** with no session, every route shows the sign-in page (email, password, "Sign in", and an error that says what to do). The header shows the signed-in handler's name and role and "Sign out". A page shows what the handler can't do and why, from `GET /api/me`, with the button disabled; the backend refuses it as well.
- **Environment:** `dashboard/vite.config.ts` sets `envDir` to the repo root only in development mode, so `npm run dev` reads `.env` and the unit and end-to-end tests set their own values. Playwright starts the dashboard with `--mode e2e`.
- **The end-to-end stand-in for Supabase Auth**, `e2e/auth.py` on port 8004: signs tokens with an RSA key of its own for the three handlers' emails and one password, serves `/auth/v1/token?grant_type=password`, `/auth/v1/user`, `/auth/v1/logout` and `/auth/v1/.well-known/jwks.json`, and answers the browser's CORS preflight. Playwright points `VITE_SUPABASE_URL` at it, for the dashboard and the backend.

### 3. The configuration in versions

- **Tables:** `versions` (`version`, `instructions`, `model`, `reasoning_effort`, `reason`, `proposed_by`, `approved_by`, `approved_at`, `created_at`, `round_id`, `status`: `current`, `kept`, `rolled_back` or `tried`), and `settings` gains `current_version`. Seeding makes version 1 from `backend/instructions/claim.md` with `openai/gpt-6-luna` at `low`, proposed by "UnderCover" and approved by nobody. Version 1 is current.
- **Recipes:** `recipes` (`version`, `text`, `reason`, `proposed_by`, `approved_by`, `approved_at`, `created_at`, `round_id`). Seeding makes version 1 from `backend/instructions/recipe.md`, the lab's first recipe, beside the claim agent's instructions. The newest recipe is the one the next round follows.
- **Runs record their version:** `runs` gains `version` and `round_id`. `create_dispatch` and `create_evaluation` record the current version (a Scoreboard evaluation and every dispatch); an evaluation in a round records the version under test. The run's `model` and `reasoning_effort` stay what was actually used, from `connections.model_settings`.
- **The claim agent builds from the run's version.** The dispatcher reads the run, fetches its version with `api.version(n)` (`GET /api/configuration/versions/{version}/agent`, `get_version_for_agent`: instructions, model and effort, and nothing else: no scores, no reason, no round) and sends it with each claim, as the lab's `Send` carries the configuration. `harness.work(claim_id, assignment)` takes an `Assignment` (run, round, `keep_waiting`, version), so the claim graph's system message is the version's instructions and its model is `chat_model(version["model"], version["reasoning_effort"])`. A claim worked with no run (the command line, a resume after a sign-off) uses the current version, from `get_current_version_for_agent`. `GET /api/instructions/{name}` and `api.instructions` go.
- **Diffs in the backend:** `backend/diffs.py`, one function over `difflib.SequenceMatcher` that returns each line as `{"kind": "same" | "added" | "removed", "text"}`, with unchanged runs folded to a few lines of context. Versions, recipes and proposals all use it.
- **Operations** (`backend/routers/configuration.py`):

| Method and path | `operation_id` | What it does |
|---|---|---|
| `GET /api/configuration` | `get_configuration` | The current version, every version newest first with its held-out and evaluation scores, status and who proposed and approved it |
| `GET /api/configuration/versions/{version}` | `get_version` | One version in full, with its diff from the one before and the model and effort before and after |
| `GET /api/configuration/versions/{version}/agent` | `get_version_for_agent` | What the claim agent works from: instructions, model, effort |
| `GET /api/configuration/current/agent` | `get_current_version_for_agent` | The same for the current version |

- **A version's scores** (`backend/round_records.py`): the average of the whole-set (not `tiny`) evaluations that rounds ran on it and that finished, by set, over every measure. The grade averages only the runs that have one; a run with no graded claims has no grade. Scoreboard evaluations never count.
- **The Configuration page** (`#/configuration`, replacing `#/instructions`): the current version's instructions, model and effort; every version in a table with its held-out accuracy, grade, cost and time per claim, status and who approved it; and, for any version, what it changed from the one before, in the diff view shared with recipes.

### 4. The Settings page

- **Stored in the database, read from there by every part of the product.** `data/improvement.json` (new) holds the lab's values: objectives `{"accuracy": 0.6, "grade": 1.0}`, noise `{"accuracy": 0.1, "grade": 0.15, "cost_per_claim": 0.15, "seconds_per_claim": 0.15}`, tolerance `{"accuracy": 0.1, "grade": 0.15, "cost_per_claim": 1.0, "seconds_per_claim": 0.25}`, a spending limit of $0.50 a round and 25 claim agents at once in the improver's evaluations. The approval limit is seeded from `data/company.json`. Seeding writes them as the `platform` setting; `backend/business_settings.py` reads and validates them in one place.
- **Every change is recorded:** `settings_changes` (`changed_by`, `changed_at`, `before`, `after`). The page lists them, newest first.
- **The approval limit applies to decisions recorded after it:** `decisions` gains `approval_limit`, written with each decision. `record_decision` holds a payout over it for sign-off, and `pay_claim` checks against the decision's own limit, so a change never moves a decision already recorded. `work_out_payout`'s `needs_sign_off` reads the setting.
- **The models allowed:** `data/models.json` (new): the lab's three models, each with its reasoning efforts and its price as numbers, dollars per million input and output tokens. Read only on the page. With `MODEL_NAME` set, the only model allowed is that one, at `default`, priced at 0.
- **Operations** (`backend/routers/settings.py`):

| Method and path | `operation_id` | What it does |
|---|---|---|
| `GET /api/settings` | `get_settings` | The approval limit, objectives, noise, tolerance, spending limit, agents at once, the models allowed and the changes made |
| `POST /api/settings` | `change_settings` | `Approver`. Takes every setting (no optional inputs), validates the ranges, records the change |

- **The page** (`#/settings`): every handler sees the settings; Dana can edit them in one form, saved after a confirmation in the dashboard's own dialog; Marcus and Priya see the form read only with a line saying only a handler who can sign off over the limit can change them. The appearance, light, dark or the same as the computer, is kept in the browser's `localStorage` and set as `data-theme` on `<html>`, with the computer's choice followed live through `matchMedia`; `styles.css` sets the dark colors from `[data-theme="dark"]` in place of the media query.

### 5. The judge

`backend/judge.py`, a module of its own, the one place that calls OpenRouter's Decisions endpoint (written once, since it's in alpha):

- `JEV`, the lab's `RUBRIC` and `JUDGE_QUESTIONS`. The state is `{"handler": {"decision", "reason", "reference"}, "agent": {"decision", "reason", "section"}}`.
- `ask(state)`: `OpenRouter(api_key=...).alpha.decisions.create(model=JEV, state=..., questions=..., server_url=JUDGE_URL, timeout_ms=10_000, retries=RetryConfig("none", ...))`. `JUDGE_URL` is read once from the environment, an origin defaulting to `https://openrouter.ai`.
- `grade(handler, agent)`: an undecided claim is `{"score": 0.0, "letter": "F", "same_grounds": 0.0, "same_section": 0.0, "cost": 0.0}` without a call; otherwise the score is Jev's `score`, the letter `GRADES[int(max(probabilities, key=probabilities.get))]`, never the score rounded, the two checks kept as probabilities, and the cost from the response's `usage.cost`. Any error from the call is "not graded" (`None`). The judge is called whether or not `MODEL_NAME` is set (the student's choice); with no `OPENROUTER_API_KEY` every claim is not graded.
- `grade_all(claims)`: the claims in parallel on a `ThreadPoolExecutor`, so 25 calls finish in about one call's time, well under the 30 seconds `agent/api.py` waits.

The backend grades an evaluation's claims as part of `finish_run` (a finished evaluation only), into a `grades` table (`run_id`, `claim_id`, `score`, `letter`, `same_grounds`, `same_section`, `cost`, null for not graded). `scoring.measures` gains `grade` (the average of the graded claims, or null with none) and `judge_cost`, kept apart from the claim agent's `cost_per_claim`. Seeding stores each label's `reference` in `answer_key`.

The scoreboard adds an "Average grade" column (the score to two places and its letter, "Not graded" when null) and the judge's cost; an evaluation's page shows each claim's letter and score with "Same grounds" and "Same section" as Yes or No (a probability of at least 0.5).

The end-to-end stand-in for the judge, `e2e/judge.py` on port 8005, answers `/api/alpha/decisions` with a fixed grade; Playwright points `JUDGE_URL` at it.

### 6. The improver

`agent/improver.py`, the agent's sixth part, a LangChain `create_agent`:

- **The model:** GPT-6 Luna at `medium` through `connections.chat_model`, or `MODEL_NAME`, with `parallel_tool_calls=False` in its model settings so a reply never holds two proposals.
- **Middleware**, LangChain's own where it has one (standard 10):
  - `HumanInTheLoopMiddleware(interrupt_on={"propose_change": {"allowed_decisions": ["approve", "reject"]}, "propose_recipe": {...}})`.
  - `ModelCallLimitMiddleware(thread_limit=MAX_MODEL_CALLS)`, the improver's model calls capped for each round (one thread a round), as the claim agent's are.
  - One small middleware of our own, `wrap_model_call`, that records each call's tokens and OpenRouter's `usage.cost` with the round, and ends the run (`jump_to="end"`) before a call when the backend says the round is stopped or has spent its limit.
- **The checkpointer:** a `PostgresSaver` of its own on the shared pool (`connections.checkpointer()`), with `durability="sync"`; the memory saver without `DATABASE_URL`. Each round's thread is new, `round-<id>-<8 hex>`, so a reseed never meets an old round's checkpoints.
- **Context:** `RoundContext(round_id)` through `context_schema`, so the tools take `runtime: ToolRuntime[RoundContext]`.
- **Instructions:** `agent/instructions/improver.md`, written as goals (standard 13): improve the claim agent's configuration for the business; what the claim agent works from (its instructions, the policy wording and the claims manual read a section at a time with its search, section and payout tools, the claim, the policy and the customer's earlier claims); what done looks like; the boundaries (a change never names a claim; nothing takes effect until a handler approves it; the business's settings are not its to change). The recipe is put in as data to follow, so it may be a list of steps.
- **Tools** (the lab's four names, since the recipe names them), each reaching the backend through `agent/improver_api.py`:
  - `read_results()`: the backend's view for the round (below).
  - `propose_change(instructions, model, reasoning_effort, reason)`: runs only after an approval, and saves the version through the backend, which takes the approver from the decision the service recorded.
  - `run_evaluation()`: asks the backend for the newest version's three evaluations, one at a time (evaluation set, held-out, held-out), each refused when likely to cost more than what's left; works each through `dispatcher.dispatch` in a fresh `contextvars.Context`, as the harness runs each claim graph, since a graph compiled without a checkpointer otherwise saves into its caller's thread; then asks the backend for the verdict and returns it with the scores. A refusal is returned to the improver, and the version is rolled back.
  - `propose_recipe(recipe, reason)`: runs only after an approval and saves the recipe.
- **Langfuse:** the improver's work in a round is one session, `improvement-round-<id>`; the claims of its evaluations are tagged `run-<id>` and `round-<id>`.

**`agent/improver_api.py`**, the improver's own client, so the claim agent's `api.py` still has no way to the scores or the handlers' decisions. It reuses `api.request` and its one base URL (standard 8); only `improver.py` imports it. `agent/tests/test_structure.py` checks both.

**What the improver sees** (`GET /api/rounds/{round_id}/results`, `read_results`, built in `backend/round_records.py` from the round's settings snapshot):

- the current version (instructions, model, effort) and its scores on both sets;
- from the current version's latest whole-set evaluation on the evaluation set: the wrong claims and the five right ones with the lowest grades, each with the claim's summary, the handler's decision, payout, reason and reference beside the agent's decision, payout, reasons and section, and the judge's grade, letter, same grounds and same section (yes or no);
- the earlier rounds: version tried, reason, held-out before and after, verdict and why, rejections and their reasons;
- the objectives, noise, tolerance and the rule in words; what's left of the round's spending limit; the models allowed.

From the held-out set it holds the scores only: no claim id, summary, decision, reason or reference.

**The rule** (`backend/verdict.py`, pure functions like `scoring.py`): the lab's `compare` and `keep_or_roll_back`, over the average of the new version's two held-out runs against the current version's held-out scores, with the round's settings. A run with no graded claims has no grade, and a version without a grade is rolled back ("it has no grade"). So is a version whose evaluations were stopped or refused. A kept version becomes current and the one before it stays `kept`; a rolled-back version is `rolled_back`.

**The spending estimate** (`verdict.estimate`): the evaluation's claims times the highest cost per claim seen so far for its model, across all runs; for a model with no runs yet, the current model's, scaled by the larger of the ratios of their input and output prices.

**What a round's spending covers:** the improver's model calls (recorded with the round), every claim of the round's evaluations (their `model_calls`, through `runs.round_id`) and the judge's calls on them (`grades.cost`). Enforced by the backend:

- `create_round_evaluation` refuses an evaluation whose estimate is more than what's left.
- `start_claim` refuses a claim of an evaluation whose round has spent its limit or was stopped, so no new claim starts; the claim stays waiting, and `finish_run` marks an evaluation with claims never started as stopped.
- Every round record (`/api/rounds/{id}/...` writes) is refused once the round is stopped.

**Rounds** (`rounds`: `round_id`, `thread_id`, `recipe_version`, `settings` (a snapshot), `stage`, `progress`, `version_tried`, `reason`, `before`, `after`, `verdict`, `why`, `proposal` (the pending one), `started_by`, `started_at`, `finished_at`; `round_decisions`: what was proposed, approved or rejected, by whom, when and the reason). Stages: `first_evaluations` (progress 1, 2 or 3 of 3), `improver_working`, `awaiting_change`, `evaluating` (1, 2 or 3 of 3), `verdict`, `awaiting_recipe`, `finished`, `stopped`. A round's cost is built from the records each time it's read.

**How a round goes**, with fixed steps in code and the improver's choices in the agent (standard 13):

1. A handler starts a round on the Improvement page. The backend refuses while a round is open ("Round 2 is open"), then passes the start to the service with the handler, as it does a dispatch, passing on a refusal.
2. The service takes the one-run lock (naming what holds it in any refusal), creates the round through the backend, which records the settings, the recipe version and who started it, and runs the first evaluations the current version still needs (one on the evaluation set and two on the held-out set, from rounds), at the round's agents at once.
3. It invokes the improver on the round's thread. When the run pauses at a proposal, the service records it with the backend, which refuses a model or effort outside the models allowed; the service then resumes at once with a rejection carrying that reason, without reaching a handler. Otherwise the round waits for a handler, and the service lets go of the lock, so dispatches and evaluations can run.
4. A handler approves or rejects on the Improvement page. The backend passes the decision to the service with the handler; the service refuses while something is running, saying what, records the decision and the handler with the backend, takes the lock and resumes the improver with `Command(resume={"decisions": [{"type": "approve"}]})` or `{"type": "reject", "message": reason}`. The backend records nothing of its own.
5. When the improver finishes, the round finishes; with nothing approved, it finishes with no version tried. An approved version the improver never evaluates is rolled back.
6. A handler stops an open round: the backend marks it stopped, refuses anything the round records after, and starts no more of its claims; the improver's middleware ends at its next model call, and the service lets go of the lock when the work in hand ends. Stopped before the verdict, the current version stays; after it, the verdict stands.
7. On startup, the service marks as stopped any round left working (first evaluations, improver working, evaluating), and leaves a round waiting for approval as it is, to be resumed from its checkpoint.

**Operations.** In the backend, one router per resource: `backend/routers/rounds.py` for the dashboard's and the service's round operations, and `backend/routers/recipes.py` for the recipe's versions:

| Method and path | `operation_id` | Who | What it does |
|---|---|---|---|
| `POST /api/rounds/start` | `start_round` | `Approver` | Refuses while a round is open; asks the service to start one |
| `POST /api/rounds/{id}/stop` | `stop_round` | `Approver` | Marks an open round stopped |
| `POST /api/rounds/{id}/approve` | `approve_proposal` | `Approver` | Passes an approval to the service |
| `POST /api/rounds/{id}/reject` | `reject_proposal` | `Approver` | Takes `reason`. Passes a rejection to the service |
| `GET /api/rounds` | `list_rounds` | open | Every round, newest first, with its stage, progress, scores before and after, verdict and cost |
| `GET /api/rounds/{id}` | `get_round` | open | One round, with its pending proposal as a diff and its decisions |
| `POST /api/rounds` | `create_round` | service | Creates a round: settings snapshot, recipe version, started by, and the first evaluations it needs |
| `POST /api/rounds/{id}/stage` | `record_round_stage` | service | Records the stage and progress |
| `POST /api/rounds/{id}/proposal` | `record_proposal` | service | Records a proposal waiting for approval; refuses one outside the models allowed |
| `POST /api/rounds/{id}/decisions` | `record_round_decision` | service | Records a handler's approval or rejection |
| `POST /api/rounds/{id}/versions` | `save_version` | service | Saves the approved change as a new version |
| `POST /api/rounds/{id}/recipes` | `save_recipe` | service | Saves the approved recipe as a new recipe version |
| `POST /api/rounds/{id}/evaluations` | `create_round_evaluation` | service | Takes `eval_set` and `version`. Refuses one likely to cost more than what's left; creates it |
| `POST /api/rounds/{id}/verdict` | `record_verdict` | service | Keeps or rolls back the version tried by the rule |
| `POST /api/rounds/{id}/model-calls` | `record_round_model_call` | service | Records one of the improver's model calls |
| `GET /api/rounds/{id}/results` | `read_results` | service | What the improver sees |
| `GET /api/rounds/{id}/spending` | `get_round_spending` | service | Spent, limit and what's left, and whether the round is stopped |
| `POST /api/rounds/{id}/finish` | `finish_round` | service | Finishes a round |
| `POST /api/rounds/stop-working` | `stop_working_rounds` | service | Marks rounds left working as stopped |
| `GET /api/recipes` | `list_recipes` | open | Every recipe version, newest first |
| `GET /api/recipes/{version}` | `get_recipe` | open | One recipe with its diff from the one before |

The agent's service gains `POST /rounds` (`start_round`, takes the handler) and `POST /rounds/{id}/decisions` (`decide_proposal`, takes the decision, the reason and the handler), both 202 or 409. `backend/agent_service.py` gains `start_round` and `decide_proposal` on the same `start` helper.

### 7. The Improvement page

`#/improvement`:

- **The open round, as it happens:** a stepper with the stages (first evaluations 1, 2 or 3 of 3; the improver working; a change waiting for approval; evaluations 1, 2 or 3 of 3; the verdict; a recipe waiting for approval; finished or stopped), polled every two seconds without the page moving.
- **A proposal waiting for approval:** the reason, the model and effort before and after, and the change to the instructions (or the recipe) in the diff view; "Approve" and "Reject" (a reason is required), each after a confirmation in the dashboard's dialog. A handler who can't approve sees why, with the buttons disabled.
- **Start a round** and **Stop round**, each after a confirmation; a refusal says what is running or which round is open.
- **The rounds so far,** newest first: the recipe version, the version tried, the reason, held-out accuracy and grade before and after, the verdict and why, who approved or rejected what and when, and the cost.
- **A chart** of the held-out accuracy and grade of each version tried, drawn in SVG with no new library: two series on their own axes, the current version marked, kept and rolled back told apart by a color and a word in the legend.
- **The recipe's versions,** each with its diff from the one before.

### 8. A dashboard that looks like enterprise software

Shared components, used by every page, new and old:

- `PageHeader` (the title, one line on what the page is for, and the page's actions), `Panel`, `DataTable` conventions (numbers right-aligned in JetBrains Mono with their units, aligned columns), `StatusBadge` (a color and a word for every status: claim, run, round, version), `Button` (primary, secondary, danger, one size), `ConfirmDialog` (the HTML `<dialog>` with `showModal`, never `window.confirm`), `DiffView` (added lines on a Sea Green tint, removed on a Raspberry tint, with `+` and `-` so color is never the only sign), `EmptyState`, `ErrorState` and `Loading` that say what to do next, and stable sizes so polling never moves the page.
- The navigation marks the page you are on (`aria-current="page"`): Queue, Scoreboard, Improvement, Configuration, Settings.
- `docs/BRAND.md` in both modes: Instrument Sans, Instrument Serif for the tagline, JetBrains Mono for numbers and ids, panels rounded with no outline, no one-edge borders or lines across the top, Sea Green and Marigold darkened for text on light and lightened on dark. It works at 1280 by 800.
- Existing pages keep how they work; they get the same header, spacing, tables and buttons.

## Modules

Checked against `docs/CODE_STANDARDS.md`. Arrows point from a module to what it depends on.

- `agent/`: `api.py` ← `tools.py` ← `harness.py`; `connections.py` (no agent imports) ← `harness.py`, `improver.py`; `api.py` ← `improver_api.py` ← `improver.py`; `harness.py` ← `dispatcher.py` ← `improver.py` ← `service.py`; `harness.py` ← `__main__.py`. `improver.py` holds the improver agent, its tools, middleware, context and how a round goes; `service.py` only parses input, holds the lock (with what holds it) and the workers, and calls the dispatcher, the harness and the improver. `test_structure.py` gains the new modules, checks that only `improver.py` imports `improver_api`, and `test_the_agent_cant_read_the_scoreboard` checks that `api.py`'s functions reach no evaluation, round, results, grade or answer-key path.
- `backend/`: `auth.py` (new: the token and the two dependencies); `business_settings.py` (new: the settings and the models allowed); `judge.py` (new); `verdict.py` (new: the rule and the estimate); `diffs.py` (new); `round_records.py` (new: a version's scores, a round's spending, progress and the improver's view); `run_records.py` (version, round, the decision's section); `scoring.py` (grade, judge cost); `seed.py` (emails, references, versions, recipes, settings); `tables.py`; `schemas.py`; `agent_service.py` (rounds); routers `configuration.py`, `settings.py`, `rounds.py`, `recipes.py` and `handlers.py` (new; `list_handlers` moves here from `reference.py` with `get_signed_in_handler`), `claims.py` (sign-off by the signed-in handler, the decision's approval limit, start refused for a spent or stopped round), `runs.py` and `evaluations.py` (sign-in, versions, grading on finish), `reference.py` (no instructions). `backend/instructions/recipe.md` (new).
- `dashboard/src/`: `auth.ts` (new, the one Supabase client) and `api.ts` (the token on every request, new types and calls); `theme.ts` (new); components `PageHeader`, `Panel`, `StatusBadge`, `Button`, `ConfirmDialog`, `DiffView`, `States` (empty, error, loading), `VersionChart` (new); pages `SignInPage`, `ConfigurationPage`, `SettingsPage`, `ImprovementPage` (new), `InstructionsPage` (goes); `App.tsx` (the session gate, header with the handler and sign out, navigation); `SignOff.tsx` (no handler list); `ScoreboardPage`, `EvaluationPage` (grades); `styles.css` (`data-theme`, the shared components). `structure.test.ts` allows only `auth.ts` to import `@supabase/supabase-js`.
- `e2e/`: `auth.py` and `judge.py` (new stand-ins), `agent.py` (records round starts and decisions), `helpers.ts` (`signIn`), every spec signed in, `improvement.spec.ts` and `settings.spec.ts` (new).
- `data/`: `handlers.json` (Marcus and Priya can't sign off over the limit), `improvement.json` and `models.json` (new), `README.md`.

Not changed: the claim agent's graph and tools, the policy wording and the claims manual, the one-dispatch-or-evaluation-at-a-time rule (extended to rounds), and the rules in `docs/SPEC.md` apart from the two the brief changes.

---

## Phase 1: The agent fitted to the standards, and sign-in

Every later page is built signed in, so sign-in comes first, after the small restructure the improver will need.

- `agent/connections.py` out of `harness.py`; effort `default` in place of `none`; `test_structure.py` updated.
- `uv add "pyjwt[crypto]"`; `backend/auth.py` with `SignedIn` and `Approver`; `handlers.email` from seeding; `handlers.json` updated; `start_dispatch`, `start_evaluation` and `sign_off` signed in, the sign-off recording the signed-in handler; `GET /api/me`.
- `npm install @supabase/supabase-js`; `auth.ts`, the token in `api.ts`, the sign-in page, the header with the handler and sign out, the sign-off panel saying why a handler can't; `envDir` in development only.
- `e2e/auth.py`; Playwright points the dashboard and the backend at it; every spec signs in through `helpers.signIn`.

Success criteria:

- [x] Test: `harness.py` imports `connections` and no longer holds `ChatOpenAI`, `ConnectionPool` or `CallbackHandler`; every existing agent test passes unchanged in behavior
- [x] Test: with `MODEL_NAME` set, `connections.model_settings` reports that model at `default`; without it, the model and effort asked for
- [x] Tests (tokens signed with a test RSA key, the JWKS client stubbed): `start_dispatch`, `start_evaluation` and `sign_off` with no token, a malformed token, an expired token, the wrong audience or an unknown email are each a 401 and change nothing
- [x] Test: Dana's sign-off of a payout over the limit records `HND-01` as `signed_off_by`; Marcus's is a 403 with the reason and the claim stays waiting for sign-off
- [x] Test: seeding stores each handler's email; `GET /api/me` returns the signed-in handler with `can_approve_over_limit`
- [x] Vitest: with no session the app shows the sign-in page; a failed sign-in says what to do; signed in, the header shows the name and "Sign out", and signing out returns to the sign-in page
- [x] Vitest: a held claim's sign-off panel for Marcus says why he can't sign off, with the button disabled, and shows no list of handlers
- [x] Vitest: `structure.test.ts` passes, with `auth.ts` the only module importing `@supabase/supabase-js`
- [x] Playwright: signing in through the stand-in on port 8004 shows the queue and the handler's name; every existing spec passes signed in; Marcus's sign-off is refused on the page and Dana's goes through
- [x] With `.env` moved out of the way, `npm run check` passes and no test reads `.env`
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: The configuration's versions and the Settings page

- `versions` and `recipes` seeded at version 1 (`claim.md`, `recipe.md`); `runs.version` and `runs.round_id`; the configuration operations; `diffs.py`; the dispatcher sending the version with each claim; `harness.work(claim_id, assignment)`; instructions and model from the version; `get_instructions` removed.
- `data/improvement.json` and `data/models.json`; `business_settings.py`; `settings_changes`; `decisions.approval_limit`; the settings operations.
- The Configuration page in place of the Instructions page; the Settings page with the appearance switch; `theme.ts` and `data-theme` in `styles.css`; `ConfirmDialog` and `DiffView`.

Success criteria:

- [x] Test: after seeding, version 1 is current with `claim.md`'s text, `openai/gpt-6-luna` and `low`, and recipe version 1 is the lab's recipe; reseeding takes both back to version 1
- [x] Test: a dispatch and a Scoreboard evaluation record the current version; with a second version made current in the test, the next dispatch records it and its claim agents get its instructions (the stub model sees them as its system message) and its model
- [x] Test: `get_version_for_agent` returns exactly `instructions`, `model` and `reasoning_effort`; `api.py` has no call that returns a version's scores
- [x] Test: `diffs.diff` on two texts written in the test gives the added, removed and unchanged lines expected, with long unchanged runs folded
- [x] Test: `change_settings` by Dana records the change with her id and the time and returns the new values; by Marcus it is a 403 and changes nothing; with no token, a 401; a negative limit or a noise of 2 is a 422
- [x] Test: a decision of $1,200 under the $1,000 limit waits for sign-off; with the limit raised to $1,500, the next decision of $1,200 is decided and paid, and the claim held before still waits for sign-off and can't be paid without one
- [x] Test: with `MODEL_NAME` set, the models allowed are that model alone at `default` with prices of 0
- [x] Vitest: the Configuration page shows the current version and the versions table, and a version's diff with additions and removals marked; the Settings page shows every setting, the models allowed with their efforts and prices, and the changes; Marcus sees it read only with the reason; Dana's save opens the confirmation dialog first
- [x] Vitest: the appearance switch sets `data-theme` on `<html>`, is remembered in `localStorage`, and "Same as the computer" follows `matchMedia`
- [x] Playwright (`e2e/settings.spec.ts`): Dana changes the spending limit, confirms, and sees the new value and her name in the changes; switching to dark mode changes the page background to `#04232E` and stays dark after a reload; the Configuration page shows version 1
- [x] With `.env` moved out of the way, `npm run check` passes
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: The judge

- `answer_key.reference` from seeding; `backend/judge.py`; `grades`; grading in parallel inside `finish_run` for a finished evaluation; `grade` and `judge_cost` in the measures; the decision's section in the run records.
- The scoreboard's average grade and judge cost; each claim's grade with its two checks on the evaluation's page; `e2e/judge.py`.

Success criteria (the judge's one call, `judge.ask`, replaced by a stub in every test):

- [ ] Test: a response whose probabilities are `{"0": 0.1, "1": 0.2, "2": 0.45, "3": 0.25}` with a score of 1.85 gives the letter B and the grade 1.85, not the letter rounded from the score; the checks stay probabilities
- [ ] Test: a claim the agent didn't decide gets F and 0 without a call to the judge
- [ ] Test: a claim whose call raises (a timeout) is not graded and left out of the average; an evaluation with no graded claims has a null grade
- [ ] Test: `ask` passes `server_url` from `JUDGE_URL`, `timeout_ms=10_000` and retries off; `JUDGE_URL` is read in one place
- [ ] Test: grading 25 claims whose stub sleeps 1 second each finishes `finish_run` in under 3 seconds
- [ ] Test: the judge's cost is recorded with the evaluation and is not in `cost_per_claim`
- [ ] Test: with `MODEL_NAME` set the judge is still called; with no `OPENROUTER_API_KEY` the stub is never called and every claim is not graded
- [ ] Test: seeding stores a reference for all 50 labels
- [ ] Vitest: the scoreboard shows the average grade with its letter, "Not graded" for none, and the judge's cost; the evaluation's page shows each claim's letter and score with Yes or No for same grounds and same section
- [ ] Playwright: an evaluation played out through the API and finished is graded by the stand-in on port 8005 and shows its grade on the scoreboard and on its page
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: The improver

The improver working in the agent's service, driven by the tests through the API on a stub model and a stub judge; nothing starts it from the dashboard yet.

- `rounds`, `round_decisions`, `model_calls.round_id`; `verdict.py`, `round_records.py`; the round and recipe operations; `start_claim` refused for a spent or stopped round; an evaluation with unstarted claims finished as stopped.
- `agent/improver_api.py`, `agent/improver.py`, `agent/instructions/improver.md`; the service's `start_round` and `decide_proposal`, the lock naming what holds it, rounds left working stopped on startup; `backend/agent_service.py`'s `start_round` and `decide_proposal`; the backend's `start_round`, `stop_round`, `approve_proposal` and `reject_proposal`.
- Langfuse: one session per round; evaluations tagged with their round.

Success criteria (every test on a stub model, a stub judge and an `InMemorySaver`):

- [ ] Test: `keep_or_roll_back` on measures worked out by hand: a version whose accuracy rises 0.12 with cost up 40% and time up 10% is kept ("accuracy improved"); one whose accuracy rises 0.12 but whose time rises 30% is rolled back ("seconds_per_claim got worse"); one under the accuracy floor is rolled back for the objectives; one with nothing past the noise is rolled back; one with no grade is rolled back
- [ ] Test: a version's scores average only the whole-set evaluations that rounds ran on it and that finished: a Scoreboard evaluation, a `tiny` one and a stopped one on the same version don't count
- [ ] Test: `read_results` holds the current version, both sets' scores, the evaluation set's wrong claims and five weakest right ones with the handlers' reasons and references and the judge's checks, the earlier rounds, the settings, what's left and the models allowed, and nothing from the held-out set but its scores (no held-out claim id, reason or reference anywhere in the JSON)
- [ ] Test: a round on version 1 with no evaluations runs one on the evaluation set and two on the held-out set before the improver's first model call, with the stage going through 1, 2 and 3 of 3; a second round on the same version runs none
- [ ] Test: a proposal is recorded and the round waits at `awaiting_change`; the configuration is unchanged until it is approved; after Dana's approval through the backend, the version is saved with her as approver, evaluated three times and kept or rolled back by the rule, and a kept version becomes current
- [ ] Test: a rejection's reason reaches the improver (it is in the stub model's next input) and it may propose again
- [ ] Test: a proposal of a model outside the models allowed goes back to the improver with the reason, no handler decision is recorded and the round never waits for approval
- [ ] Test: an approval while a dispatch runs is a 409 naming the dispatch, and nothing is recorded; an approval, a rejection, a stop or a start by Marcus is a 403; with no token, a 401
- [ ] Test: with a round's limit set so the next evaluation's estimate is more than what's left, `run_evaluation` is refused with the estimate and what's left, and the version is rolled back; an evaluation whose round spends its limit partway starts no more claims and shows as stopped; the estimate for a model with no runs is scaled by the larger price ratio
- [ ] Test: a round stopped while waiting for approval, and one stopped during its evaluations, leave the current version as it was and refuse anything the round records after; a round stopped after its verdict keeps it
- [ ] Test: a round keeps the settings it started with after `change_settings` changes them, and its verdict uses them
- [ ] Test: a round in which the improver proposes nothing finishes with no version tried; only one round is open at a time
- [ ] Test: after an approved change and an approved recipe, the next round follows recipe version 2 and records it
- [ ] Test: the improver's model calls are recorded with the round and count against its limit with its evaluations' claims and the judge; past `MAX_MODEL_CALLS` the round ends
- [ ] Test: restarting the service with a round waiting for approval leaves it waiting, and an approval afterwards resumes it from its checkpoint; a round left evaluating is marked stopped
- [ ] Test: with Langfuse keys set (no network), the improver's config has `langfuse_session_id` `improvement-round-<id>` and an evaluation's claims have the tags `run-<id>` and `round-<id>`
- [ ] Test: `test_the_agent_cant_read_the_scoreboard`: `api.py` has no function for evaluations, rounds, results, grades or the answer key, and only `improver.py` imports `improver_api`
- [ ] Every new operation in the backend and the service has an `operation_id`, a one-line docstring and no optional inputs
- [ ] With `.env` moved out of the way, `npm run check:python` passes with coverage at or above 80%
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 5: The Improvement page

- `ImprovementPage.tsx` with the stepper, the proposal and its diff, approve and reject with confirmations, start and stop, the rounds, `VersionChart` and the recipe's versions; the Improvement link; `e2e/agent.py` recording round starts and decisions; `e2e/improvement.spec.ts`.

Success criteria:

- [ ] Vitest: each stage shows as the brief lists it, with 1, 2 or 3 of 3 for the evaluations, and the page keeps its layout as it polls
- [ ] Vitest: a change waiting for approval shows the reason, the model and effort before and after and the instructions' diff; approving and rejecting each open the confirmation dialog first; a rejection needs a reason
- [ ] Vitest: for Marcus, start, stop, approve and reject are disabled with the reason
- [ ] Vitest: the rounds list newest first with the scores before and after, the verdict and why, who decided what and when, and the cost; the chart draws a point for the accuracy and the grade of each version tried; the recipe's versions open to their diffs
- [ ] Vitest: an empty page (no rounds yet) says how to start one; a failed load says what to do next
- [ ] Playwright: Dana starts a round, which reaches the stand-in on port 8003 with her handler id; a round and a proposal played out through the API show the diff, and her approval after the confirmation reaches the stand-in as an approval from her
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 6: The look of the whole dashboard

- `PageHeader`, `Panel`, `StatusBadge`, `Button`, the states and the table conventions on every page, new and old; the navigation marking where you are; spacing, alignment and units checked page by page in both modes; nothing changes how the existing pages work.

Success criteria:

- [ ] Vitest: every page renders one `PageHeader` with a title and a line on what it is for; the navigation link of the page you're on has `aria-current="page"`
- [ ] Vitest: every status (claim, run, round, version) renders a color and a word; money and percentages in tables are right-aligned with their units
- [ ] Vitest: no component calls `window.confirm`; every action that changes the agent or a setting goes through `ConfirmDialog`
- [ ] Every existing Vitest and Playwright test passes unchanged in what it checks
- [ ] In the browser at 1280 by 800, signed in as Dana, every page (sign-in, queue, a claim, a claim waiting for sign-off, the scoreboard, an evaluation, Improvement, Configuration, Settings) shows no horizontal scroll and nothing moves on a refresh, in light and dark mode
- [ ] With `.env` moved out of the way, `npm run check` passes
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 7: Checked live, and the documents

On Supabase with `npm run dev` and the default model (with `MODEL_NAME` and `MODEL_REQUESTS_PER_MINUTE` out of `.env`; see the student's choices). One `npm run seed` first, then only these runs. The browser steps use the Playwright MCP server, signing in with `HANDLER_PASSWORD`.

- [ ] Signed in as Dana Whitfield, run two rounds from the Improvement page: reject the first proposal with a reason, approve the next one, and approve the rest. Each round shows on the page as it happens (first evaluations, the improver working, waiting for approval, evaluations 1 to 3 of 3, the verdict, the recipe waiting, finished)
- [ ] Afterwards the rounds show the scores before and after, the verdict and the cost; the Configuration page shows the versions and their diffs; the recipe's versions show theirs
- [ ] Through Langfuse's API, each round's improver traces are found in one session, `improvement-round-<id>`
- [ ] Report how far version 1's two held-out runs differed on accuracy, the grade, cost per claim and time per claim, beside the noise and tolerance
- [ ] Start a dispatch at N=25 on the current version, which records that version
- [ ] Signed in as Marcus Oyelaran, a payout waiting for sign-off can't be signed off and the settings can't be changed, with the reason shown and the backend refusing; signed in as Dana Whitfield, the same payout is signed off and paid
- [ ] Screenshots of every page in light and dark mode; a fresh subagent reviews them once, as a senior product designer would, against `docs/BRAND.md` and point 8 of the brief, and what it finds is fixed
- [ ] Report what the live checks spent, from the records and from the OpenRouter key's usage; on GPT-6 Luna, under $1
- [ ] `docs/SPEC.md` (the approval limit as a setting; the improver reading the evaluation set's decisions and reasons, the claim agent never seeing them and nothing in the agent reading the held-out set's; sign-in; the improver; what the team needs to see), `docs/TECH_STACK.md` (sign-in, versions, the judge, the improver, `connections.py`, settings), `docs/PROCESS.md` (rounds as live runs, `HANDLER_PASSWORD` for browser checks), `docs/CODE_STANDARDS.md` (rules 7 and 13 for the improver and its client, `connections.py` and the dashboard's Supabase client; rule 8 for `improver_api.py` and `auth.ts`), `docs/STATUS.md` (what's built, how to run it, what was checked live) and `data/README.md` (`improvement.json`, `models.json`, the handlers) describe the product as it now is
- [ ] `npm run dev` starts everything on Windows too: every script a `uv run` command or a `.mjs` file
- [ ] With `.env` moved out of the way, `npm run check` passes; the whole change is reviewed once more against `docs/CODE_STANDARDS.md`
- [ ] The phase's diff passes a review against `docs/CODE_STANDARDS.md`
