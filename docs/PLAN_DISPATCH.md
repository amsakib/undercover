# Plan: limit, stop and resume the agent's work

The request, from the person running UnderCover on free OpenRouter models:

1. **Limit a dispatch.** Choose how many claims a dispatch works, as well as how many at once. With 3 agents and at most 5 claims, it works 3 in parallel and ends when 5 are done.
2. **Stop work.** Stop a running dispatch, or the work on one running claim.
3. **Resume it.** Stopped work keeps its progress, and the agent picks it up when asked to.

Built on the product as `docs/STATUS.md` describes it.

## What exists today

- `create_dispatch` (`backend/run_records.py`) puts every claim in progress, sent back or waiting into the run. `concurrency` only sets how many go at once.
- A claim's progress is saved after every step, and `harness.carry_on` picks it up from the last one. Resuming is therefore mostly built: what's missing is a way to stop on purpose and a way to ask for the rest.
- A round can be stopped. A dispatch, an evaluation and a claim can't.
- On AgentCore Runtime each payload goes to a session of its own (`backend/agent_transport.py`), so a "stop" sent to the agent could reach a process that isn't doing the work. A stop has to be a record in the app that the agent reads, as it already is for a round.

## Decisions

### 1. The limit is applied when the run is created

`POST /api/dispatches/start` takes `max_claims`: a whole number from 1, or `null` for every claim. `create_dispatch` keeps the first `max_claims` of the claims it would have taken, in today's order (oldest submitted first). The dispatcher doesn't change: it already works the run's claims `concurrency` at a time and ends when they are done.

- The limit counts claims, not attempts. One that fails and is tried again in the same dispatch is still one claim, and so is one held for a sign-off.
- No new column: the run's claims are the limit.
- `DEFAULT_MAX_CLAIMS = 5` lives in `backend/schemas.py` and reaches the dashboard through `/api/runs/settings`. Five claims take about 35 model requests, and OpenRouter's free limit is 50 a day.

### 2. A stop takes effect before the next model call

The claim agent asks the app "has a stop been asked for?" at the start of its two nodes that call a model, `check` and `agent`. If so it raises `Stopped`, which isn't retried, and the harness tells the app that the claim has stopped.

- **No model call starts after the agent sees the stop.** Retries run the node again, so each retry asks first.
- **Nothing is left half done.** A model call already sent finishes and its tools run. If that records a decision, the claim is paid or held as usual and ends decided, not stopped.
- **It isn't instant.** A stop waits for the model call in flight (up to 120 s), a wait between retries (up to 60 s in a claim, 120 s in the dispatcher) or the shared rate limiter. The dashboard shows "Stopping" until then.
- LangGraph's own `RunControl.request_drain()` ends a graph after any step, so it could stop a claim between its decision and its payment. Asking before a model call can't.

### 3. A stopped claim has a status of its own

`stopped` joins the claim's statuses. The status column is text, so this needs no migration.

| From | What happens | To |
|---|---|---|
| `in_progress` | A handler asks for a stop, and the agent reaches its next model call | `stopped` |
| `in_progress` | A handler asks for a stop, and no agent is working on it | `stopped`, at once |
| `in_progress` | It fails while a stop is waiting | `stopped`, or `needs_handler` after its second failure |
| `stopped` | A handler resumes it, or its dispatch | `in_progress`, on the same thread and as the same attempt |

**A new dispatch leaves stopped claims alone.** They are worked again only when someone asks. Claims left in progress by a crash or a rate limit are still carried on by the next dispatch, as today.

### 4. A stopping dispatch still counts as running

If it counted as stopped straight away, a new dispatch could start while the old one's agents were still finishing, and two agents would work one claim.

- `POST /api/dispatches/{run_id}/stop` sets the run's existing `stop_reason` ("Stopped by Dana Whitfield") and leaves it `running`. That pair means "stopping".
- Claims not started yet stay `waiting`: the app refuses to start them, as it does for a stopped round.
- Claims being worked stop as in decision 2.
- When the last one lets go, the dispatcher calls `finish_run`, which marks the run `stopped`, or `finished` if every claim was done anyway.
- If the agent has said nothing for five minutes, the stop takes effect at once.

### 5. Resuming

- **A claim:** `POST /api/claims/{id}/resume`. The agent takes the claim, which only the first caller gets, and carries it on outside any run, as a sent-back claim is today. If the agent can't be reached, the handler is told and the claim stays `stopped`.
- **A dispatch:** `POST /api/dispatches/{run_id}/resume` starts a new dispatch of the latest one's unfinished claims, with the same number at once. If 2 of 5 were done, it works the other 3. It's a new run so that each run's cost, time and version stay true. It also works after a crash, or a dispatch that ended with claims still rate limited.

Any signed-in handler can stop and resume, as any can start a dispatch.

### 6. One new table

`claim_stops`: `claim_id` (key), `asked_by`, `asked_at`. A row is a stop that hasn't taken effect yet, and it's deleted when it has. It's a table, not columns on `claims`, because `metadata.create_all` adds missing tables but never columns, so **no reseed is needed** and live records are kept. The app creates it the next time it starts, on a laptop or on Render. On Lambda the app never creates tables, so start it once on the laptop against the same database first.

## Modules

| Module | Change |
|---|---|
| `backend/stop_records.py` (new) | Asking for a stop, whether one is asked for, and whether an agent is working on a claim |
| `backend/routers/stops.py` (new) | The claim's stop, stopped and resume routes |
| `backend/routers/runs.py` | The dispatch's stop and resume routes; `finish_run` ends a stopping run |
| `backend/run_records.py` | `max_claims`; a dispatch from a run's unfinished claims; settling stops when a run ends; `stopping`, `unfinished` and the summary's `stopped` and `not_started` |
| `backend/routers/claims.py`, `sent_back.py` | Refuse to start a claim of a stopping dispatch; `release` respects a waiting stop; `take` also takes a stopped claim, and becomes `take_claim` |
| `backend/agent_service.py` | `carry_claim_on` |
| `agent/api.py`, `graph.py`, `harness.py` | The question, `Stopped`, and telling the app |
| `agent/operations.py` | A `carry_claim_on` payload |
| `dashboard/src/` | The limit on the start form; a new `StopResume.tsx` used by `RunPanel.tsx` and `ClaimPage.tsx`; the new status |
| `agent/copilot/` | `max_claims` on `start_dispatch`; stopped claims in what needs a handler |

Routes:

| Method and path | Who | What it does |
|---|---|---|
| `POST /api/dispatches/{run_id}/stop` | Handler | Stops a running dispatch; a 409 if it isn't running |
| `POST /api/dispatches/{run_id}/resume` | Handler | Starts a dispatch of its unfinished claims; a 409 if something is running, it isn't the latest, or nothing is left |
| `POST /api/claims/{id}/stop` | Handler | Asks for a stop; a 409 unless it's in progress, or if it's an evaluation's copy |
| `POST /api/claims/{id}/resume` | Handler | Resumes a stopped claim; a 409 for any other |
| `GET /api/claims/{id}/stop` | Agent's key | Whether the agent should stop |
| `POST /api/claims/{id}/stopped` | Agent's key | The agent has stopped; repeating it changes nothing |

## Phases

### Phase 1: limit a dispatch

Useful by itself, so it goes first.

- [x] `max_claims` of 5 on a fresh seed gives a run of the 5 oldest claims; `null` gives all of them; more than there are gives all of them; 0 is a 422
- [x] A claim the agent is resuming isn't counted towards the limit
- [x] A dispatcher test with 3 at once and 5 claims never has more than 3 going, works exactly 5 and finishes; the rest are still `waiting`
- [x] A claim that fails once in a limited dispatch is tried again and no sixth claim starts
- [x] The start form shows "Claims to work", filled in with 5; cleared, it sends `null` and says that every claim will be worked
- [x] The Copilot's `start_dispatch` passes on a limit the handler gives, or the default of 5, and says how many claims the dispatch took
- [x] The end-to-end test starts a dispatch with a limit and sees that many claims
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 2: stops and resumes in the app

- [x] Stopping a claim an agent is working leaves it `in_progress` with `stopping` true; once the agent says it has stopped, it's `stopped`, with a step naming who asked
- [x] Stopping one that no agent is working makes it `stopped` at once
- [x] Stopping a dispatch leaves it `running` with `stopping` true, refuses to start its waiting claims, and refuses a new dispatch
- [x] `finish_run` on a stopping dispatch makes it `stopped` with the reason, or `finished` if nothing was left
- [x] A stopping run whose agent goes quiet is stopped by the next start, with the handler's reason kept, and its claims in progress become `stopped`
- [x] A new dispatch leaves out `stopped` claims; resuming a dispatch takes exactly its unfinished ones
- [x] If the agent can't be reached, a resume says so and the claims keep their statuses
- [x] Two requests to take one stopped claim: one gets it, the other a 409
- [x] Handler routes refuse the agent's key, agent routes refuse a handler, and none of the new routes is among the Gateway's operations
- [x] An existing database without `claim_stops` gets the table on start, with its records unchanged
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 3: the agent stops and carries on

All with stub models.

- [x] A stop asked for during a model call lets that call's tools finish, then makes no further model call
- [x] A stop asked for between rate-limit retries: the next retry makes no model call
- [x] A stop asked for while `record_decision` runs leaves one decision, paid once, and the claim `decided`
- [x] A stopped claim, resumed, has the same thread and attempts, repeats no tool call, and is decided once
- [x] The same holds when it's resumed on a new graph over the same checkpointer, as after a restart
- [x] A claim stopped before it read a handler's send-back note gets the note when resumed
- [x] Stopping a dispatch of 5 at 2 at once, after the first is decided: that one stands, those going become `stopped`, the rest stay `waiting`, and the run ends `stopped`. Resuming decides the others, none twice
- [x] Stopping one claim in a dispatch leaves the others going and the run `finished`
- [x] Evaluations and rounds behave as before: their tests pass unchanged
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 4: the dashboard

- [x] A running dispatch has "Stop dispatch", which becomes a disabled "Stopping" until it ends
- [x] A dispatch that ended with claims unfinished has "Resume dispatch", with how many are left
- [x] A claim has "Stop" while it's in progress and "Resume" once it's stopped, on its page and on its row in the dispatch
- [x] `stopped` has a badge, a status card and a line in the dispatch's summary; claims never started are listed as not started, no longer as in progress
- [x] The claim's activity shows who stopped it and doesn't say "Working" while it's stopped
- [x] A refusal from the backend shows beside the button
- [x] End-to-end tests cover stopping and resuming a dispatch and a claim against the stand-in agent
- [x] Light and dark mode checked through the Playwright MCP server on the end-to-end stand-ins
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

### Phase 5: the Copilot, the documents and a live check

- [x] The Copilot lists stopped claims among what needs a handler; asked to stop or resume, it says where on the dashboard to do it
- [x] `docs/SPEC.md`, `docs/CODE_STANDARDS.md` (the module list), `docs/FREE_MODEL.md`, `docs/RENDER.md` (both warn that a dispatch takes every claim) and `context/data_dictionary.yaml` (`sent_back` and `stopped` added to the claim's statuses) are up to date
- [x] `npm run check` passes
- [ ] **Live, on the free model in `.env`, at most 5 claims and about 35 requests, with no reseed.** You sign in by hand. Start a dispatch with 2 at once and a limit of 4, stop one claim, then stop the dispatch. Check in the records that no model call starts after each claim is marked `stopped`. Resume both, and check that exactly 4 claims were worked and none was decided or paid twice
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

One commit at the end of each phase. Nothing is pushed or deployed.

## Not included

- **Stopping or resuming an evaluation.** It has its own copies and is graded when it ends. The agent's side would work for it as it is, so it's a small follow-up.
- **Stopping a model call already sent.** It has already used a request of the free limit.
- **A limit on model requests or cost.** The limit is on claims.
- **Stop and resume as tools of the Copilot.**

## Known gap

A claim worked from the command line (`uv run -m agent CLM-1001`) sends no heartbeat, so the app can't tell it's being worked. A stop marks it `stopped` at once, and the agent ends at its next model call. Resuming it within that moment could put two agents on it.
