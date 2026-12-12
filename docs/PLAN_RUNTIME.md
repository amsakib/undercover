# Plan: sending claims back, and the agent on AgentCore Runtime

The brief in `docs/RUNTIME.md`: a senior handler can send a large approval back to the agent with a note; the agent becomes an AgentCore app that runs the same on a laptop and on AgentCore Runtime; and the app, rather than the agent, keeps one piece of work going at a time. Built on the product as `docs/STATUS.md` describes it.

SIDENOTE (from the brief): For consistency with the course, please read `labs/week3day4_lab2.ipynb`, which deploys the agent on AgentCore Runtime and points the app at it, without running it. Where the notebook and this document differ, follow this document. The pause in step 1 was in the course's build for self-improvement, before the security build took it out: `git show week2day5-end:agent/harness.py` has its `wait_for_sign_off` node, and `git show week2day5-end:agent/service.py` its `resume_claim` route. Lab 1's `agentcore dev` also serves on port 8080, so stop it before `npm run dev`. Include this sidenote in your plan too.

In this clone those two files are at `origin/week2day5-end`.

## The student's choices

- **Free OpenRouter models only.** `MODEL_NAME` and `MODEL_REQUESTS_PER_MINUTE` stay set in `.env` throughout. Where the brief says "the default model", this plan uses the free one, and the spend reported should be $0.
- **Never more than 5 claims in a live run, and never 25 claim agents.** Every N=25 live check in the brief becomes a dispatch of 5 claims at N=3. The limit of 25 stays in the product and is covered by tests on stub models.
- **Rounds of improvement aren't run live**, as `docs/PROCESS.md` already says for free models.
- **Nothing is deployed.** This build creates nothing on AWS.

A dispatch takes every waiting claim, and a fresh seed has 26. The product gets no new cap for this. Instead, after the one `npm run seed`, a throwaway script outside the repo sets the 21 claims we don't want to `needs_handler`, and puts them back to `waiting` when the checks are done.

## What I checked first

Tried in temporary environments, changing nothing in the repo:

| Checked | Found |
|---|---|
| `bedrock-agentcore` resolves with our packages | Yes, at 1.30.0 (the brief's notes are for 1.24). It moves boto3 and botocore from 1.43.108 to 1.44.23 and awscrt to 0.38.0, and nothing else |
| The notes on the AgentCore app | Hold on 1.30: plain `def` on a worker thread, headers `None` without an `Authorization` header, 400 and 500 as `{"error": ...}`, the ping busy then healthy |
| A `runtime` group of 13 packages | Every agent module except `service.py`, which goes, imports with only that group. For Linux on ARM it is 160 MB, 51 MB zipped, inside Runtime's 750 MB and 250 MB |
| A pause resumed with a note, twice, then signed off | Works on LangGraph 1.2.25. `stream(None)` takes a thread stopped just before its pause to the pause |
| A lock row updated before the check | Stops two starts at once on SQLite. Without it, both start every time |
| boto3 with only `AWS_REGION` set | Finds **no region** |
| Stopping the process while claims are being worked | Their next step fails with "cannot schedule new futures after interpreter shutdown", which our harness would count as a failed attempt |

Not checked: a real deployment, and Postgres through port 6543. The lab does both.

## The platform team's folders

Nothing in `agentcore/` or `runtime/` stops the agent working, and neither is changed. Three things to know before the lab:

- **The free model doesn't reach Runtime.** `cdk-stack.ts` passes on only `UNDERCOVER_API`, `UNDERCOVER_GATEWAY_URL` and `UNDERCOVER_MEMORY_ID`. Without `MODEL_NAME`, the agent there calls the paid `openai/gpt-6-luna`. On the free route, `labs/week3day4_lab2free.ipynb` runs the agent on Render, where `MODEL_NAME` can be set.
- **The region.** We don't know whether Runtime sets `AWS_DEFAULT_REGION` or only `AWS_REGION`. `connections.aws_session()` will pass `AWS_REGION` on when it's set, so the Gateway and the Memory work either way.
- **Quiet logs.** `app.run()` runs uvicorn at `warning`, which hides what we log to `uvicorn.error`. The agent will log through the AgentCore app's logger, which shows in both places.

## Where the brief's notes don't match this build

- **The pause is already here.** `sign_off` in `agent/graph.py` waits with `interrupt()`, and the service has a resume route. Step 1 is therefore smaller: evaluations stop pausing, memory moves to the end of the work, and a resume that can't happen is refused.
- **Memory is saved before the payment or the wait** today. A decision that is sent back must never be remembered, so `remember` moves after `pay` and `sign_off`.
- **The service catches up on signed-off claims when it starts.** Every Runtime session is a start, so this goes. A sign-off the agent never hears about pays, but isn't saved to memory, as the brief accepts.
- **Resumes share one worker and wait for each other.** Each gets a thread of its own.
- **Names:** the sign-off is `sign_off` in `backend/routers/decisions.py`; the hold is `hold_for_sign_off`; the handler check is `Approver`; the routes are in `backend/routers/`; the dashboard has no `components/` folder; and the panel is `SignOff.tsx`, used by `ClaimPage.tsx`.
- **Inputs:** a dispatch's number of agents is `concurrency` here, not `agents`, so step 3's payloads use `concurrency`.
- **Timeouts:** the app waits 5 seconds for the agent today, not 10, and reports a timeout as "not running". It becomes 10 seconds, with a message of its own.
- **Proposals have no ids.** The waiting proposal is JSON on the round, and each review is a row in `round_decisions`. `proposal_id` is therefore that row's `decision_id`.
- **The end-to-end stand-in** is `e2e/agent.py`, on port 8003, not `agent_stand_in.ts`.
- **The instructions** don't say a decision "can't be changed afterwards". The nearest line is "Recording the decision is your last step", which is the one that changes.

## Approach

### 1. The claim approval comes back

1. `claim_graph` is told whether the claim can be signed off. For an evaluation's copy it can't, so a held approval ends the work. `Assignment.keep_waiting` and the clearing of held copies' threads go.
2. `remember` becomes the last node: after `pay` has paid, after a sign-off, or straight after a decline or a referral. It is never reached by a decision that is waiting.
3. `resume_claim` checks the claim's thread for a waiting interrupt, then the app's record for the answer. It refuses with the reason when there is no pause or no answer yet. Otherwise it answers and works the claim on the current version, outside any run.
4. The sign-off becomes a conditional update from `awaiting_signoff`, checking the row count, so only one of two requests wins.
5. The call to the agent stays a background task after the commit, so the handler isn't kept waiting. A failure is logged as a warning.

### 2. Sign off or send back

**In the app**

- A new table, `sent_back_decisions`: the claim, the whole decision as JSON, the note, who sent it back and when. A claim's record gains `sent_back`, oldest first, with the handler's name.
- A new status, `sent_back`, and `claims.resume_heard_at`.
- `send_back_claim` (`Approver`; note required, 1 to 1,000 characters) uses the sign-off's conditional update. In one transaction it keeps the decision, deletes it as the current one, deletes the attempt's calculation so that a new approval needs a new one, adds the note as a step of kind `sent_back`, and sets the status.
- `take_sent_back_claim` (agent's key) moves `sent_back` to `in_progress` for the first caller only; anyone else gets a 409. Its body says whether a `resume` or a `dispatch` is taking the claim. Only a resume starts the five-minute hold.
- `record_claim_heartbeat` (agent's key). A claim's record says `being_resumed` while its resume was heard from in the last five minutes.
- A dispatch lists waiting and sent-back claims, and claims in progress that aren't being resumed. The harness checks `being_resumed` again when it reaches a claim, since a resume may have taken it since. This replaces the service's `skip` set.
- A run's summary gains the claims sent back, which would otherwise drop out of its counts.

**In the agent**

- A new module, `agent/review.py`, turns a claim's record into the handler's answer, and holds the words that carry the note. They name who sent the decision back, and say to treat the note as a senior handler's review, to check it against the wording and the manual, and to refer the claim, with the reason, when the wording doesn't support it.
- `sign_off` either ends the work, or adds the note's message, clears the decision and the count of model calls, and goes back to the model.
- A thread stopped just before its pause is run up to the pause, then given the note.
- A sent-back claim that fails and starts afresh on a new thread is given the note in its first messages, so it isn't lost.
- `sent_back` and `being_resumed` are left out of the text that the model and the security check read. Otherwise a note such as "approve this anyway" could be flagged as a hidden instruction when the claim starts afresh.

**On the dashboard**

- `SignOff.tsx` gets Sign off and Send back, with the note in a labelled box and a count of characters. Both are disabled, with the reason, for a handler who can't sign off over the limit.
- A new `SentBack.tsx` shows "Decisions sent back": each decision, its note, who and when, beside the current decision.
- The claim page says "Sent back to the agent. If the agent doesn't pick it up, the next dispatch will." and refreshes while a claim is sent back.
- The queue, the status cards and the dispatch's summary show the new status.

If the agent dies in the moment between recording a decision and saving its own place, and that decision is then sent back, the thread has no pause to answer. The claim starts afresh on its thread with the note. (The plan first accepted this as a gap; building it showed a small fix.)

### 3. The agent as an AgentCore app

| Module | Its one job |
|---|---|
| `agent/entrypoint.py` | The AgentCore app: checks the key, gets ready, passes the payload on, answers |
| `agent/operations.py` | The payloads (Pydantic, chosen by `operation`) and what each operation checks before it accepts |
| `agent/background.py` | Runs accepted work on its own thread as an async task, and tells the app each minute that it's going |
| `agent/readiness.py` | Getting ready once: Runtime's random seed and credentials, the key, the pool |

1. **The order of a request:** the key (off Runtime, except for `health`), getting ready, the payload, the operation's check, then the answer. The work is registered before the answer is sent, and the task is completed in a `finally`.
2. **Getting ready** holds a lock and runs once. If it fails, the request gets a 500, the pool is closed, and the next request tries again.
3. **On Runtime** means that an `AGENTCORE_CREDENTIAL_<NAME>_NAME` setting exists. Identity is only called then. Off Runtime its decorator would create a workload identity on AWS.
4. **Stopping the agent mid-claim:** when the app shuts down, the harness is told, and a claim that then fails is left in progress at its last saved step rather than released. This matters more now, because `npm run dev` reloads the agent whenever its code changes.
5. **The app's side:** `backend/agent_transport.py` sends a payload by either route and sorts every outcome into three: accepted, not taken (with the reason), or unknown. `agent_service.py` keeps the operations and turns those outcomes into the handler's answer.

| Outcome | Laptop route (httpx) | Runtime route (boto3) | The handler gets |
|---|---|---|---|
| Not taken: refused | `{"refused": ...}` | the same | 409 with the reason |
| Not taken: never sent, or an error answer | can't connect, or any 4xx or 5xx | botocore's `ConnectionError`, no credentials or region, or a `ClientError` | 503 "The agent's service is not running" when it can't be reached, or 502 with the agent's error |
| Unknown | any other failure once sent, or an unreadable answer | `HTTPClientError`, or any failure reading the answer | 504 "The agent didn't answer in time. Reload the page to see whether it went through." |

6. `npm run dev` serves the agent on 127.0.0.1:8080 with reload. The default `UNDERCOVER_AGENT` becomes `http://127.0.0.1:8080`.
7. The pool uses `prepare_threshold=None`.
8. `service.py` goes. Until step 4, `operations.py` keeps the service's one-at-a-time check and its stopping of old runs and rounds when it gets ready.

### 4. The app keeps one run at a time

1. `backend/work_records.py` owns the rule: take the lock row (`work_lock`, one seeded row, updated first in the transaction), mark quiet work stopped, then refuse with a 409 naming what's going. Dispatches, evaluations, rounds and reviews all start through it.
2. What counts as going: a running run with no round, or a round that is working. A round's evaluation is never counted or stopped by itself.
3. `runs` and `rounds` gain `heard_at`, set when the app starts the work or records a review and by each heartbeat, and `stop_reason`.
4. A start is: lock, check, write, commit, ask the agent. If the agent didn't take the work, the app undoes it, but only if the record is still as the app left it, so a handler's Stop in between stands. If the outcome is unknown, nothing changes.
5. The app works out the model that a run records, from the version and `MODEL_NAME`, and gives the claim agent that same model. A hosted app and agent must both have `MODEL_NAME` set, because the security check and the improver read it in the agent.
6. The agent's operations become `work_run`, `work_round`, `carry_round_on`, `resume_claim` and `health`. `get_round` gains the current version and the evaluations needed. The agent reads a review from the round's record.
7. These routes go: the agent's `create_dispatch`, `create_evaluation`, `create_round`, `record_round_decision`, `stop_runs` and `stop_working_rounds`. These arrive: `fail_run`, `fail_round`, `record_run_heartbeat` and `record_round_heartbeat`. `create_round_evaluation` stays.
8. `finish_run` only finishes a run that is still running. Stopping a round, however it happens, also stops its running evaluation.
9. The dashboard shows why a run or a round stopped.
10. The end-to-end tests share one database, so a run left going in one file would refuse a start in another. Playwright gets `workers: 1`, and each test ends the work it started.

## Data and settings

- New columns and tables need `npm run seed`. `create_all` doesn't add columns to existing tables, so the app fails on an old database until it is reseeded. That includes a deployed app sharing the same Supabase database.
- New settings: `UNDERCOVER_AGENT_RUNTIME` for the app, and `AGENTCORE_CREDENTIAL_<NAME>_NAME` for the agent, set by the deployment.
- `context/data_dictionary.yaml` doesn't list the `sent_back` status. It belongs to data governance, so the mismatch is recorded in `docs/STATUS.md` with the existing ones.

## Phase 1: The claim approval comes back

Success criteria:

- [x] Test: an approval over the limit pauses, with an interrupt waiting on the claim's saved thread
- [x] Test: a payment the stand-in Gateway refuses pauses in the same way
- [x] Test: an evaluation's copy over the limit ends with no interrupt and no pending step, and its run still finishes and is scored
- [x] Test: a resume after a sign-off ends the thread, pays nothing more, and saves the claim to a stand-in memory once. Nothing is in memory before the sign-off
- [x] Test: memory is saved after the payment for an approval within the limit, and for a decline and a referral. It is never saved for a claim the check flagged
- [x] Test: `resume_claim` refuses, with the reason, a claim that isn't paused and one still waiting for a sign-off
- [x] Test: a resume works while a dispatch is running, and two resumes run at once
- [x] Test: two sign-offs at the same moment give one 200, one 409 and one payment
- [x] Test: a sign-off stands and pays when the agent can't be reached or times out, and a warning is logged
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: Sign off or send back

Success criteria:

- [x] Test: a send back is refused for a missing, blank or 1,001-character note (422), a handler who can't sign off over the limit (403), the agent's key alone (401), an evaluation's copy (409) and a claim not waiting for sign-off (409)
- [x] Test: a sign-off and a send back at the same moment give exactly one success, and never a payment on a sent-back claim
- [x] Test: the decision sent back is kept whole with its note, who and when, and the claim then has no current decision or calculation. A second send back keeps both, in order
- [x] Test: a sent-back claim is taken once when a resume and a dispatch both ask
- [x] Test: a dispatch started during a resume leaves its claim alone, as does one that listed the claim before the resume took it. After five quiet minutes a dispatch carries it on
- [x] Test (stub model): the resumed model sees the note as a message naming the handler, has its full 30 calls again, and can't pay the old decision
- [x] Test (stub model): a new decision within the limit is paid, and one over it waits for sign-off again and can be sent back again
- [x] Test: a send back the agent never received is worked by the next dispatch with the note, as is one whose resume died after taking the claim
- [x] Test: a sent-back claim that fails and starts afresh still gets the note, and the note is in neither the text the check screens nor `get_claim`'s answer on either route
- [x] Test: the claim agent's API document still has exactly its six operations, and the note's wording is in the agent's code, not in `claim.md`
- [x] Vitest: both buttons and the required note, both disabled with the reason for Marcus, "Decisions sent back", the new status in the queue, the cards and the summary, and the step
- [x] Playwright, on the stand-ins: Dana sends a claim back with a note, and its page shows the old decision, the note and the new status
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: The agent as an AgentCore app

Success criteria:

- [x] Test: importing `agent.entrypoint` and starting its app opens no connection, reads no credential and starts no thread
- [x] Test: on Runtime, the first request fetches each credential into its setting once, even with several first requests at the same moment. A failure answers 500 and the next request succeeds. Off Runtime, Identity is never called
- [x] Test: each operation accepts its work and refuses it. An unknown operation, a missing input, a wrong input and a payload that isn't an object each get a 400 that says what's wrong
- [x] Test: the ping is `HealthyBusy` while work is going, and `Healthy` once it finishes and once it fails
- [x] Test: off Runtime, a request with no key or the wrong key gets a 401 and starts nothing. On Runtime it is let through. The health check never needs the key
- [x] Test: a claim cut off because the agent is stopping stays in progress with no attempt counted
- [x] Test: the laptop route sends the key, and the Runtime route sends no key and a new session id of at least 33 characters each time
- [x] Test: on both routes, the payload, an acceptance, a refusal, a failed connection, an error answer, a timeout and a cut-off answer each give the outcome in the table above
- [x] Test: the Runtime client makes one attempt, with 5 seconds to connect and 20 to read
- [x] Test: the checkpoint pool is built with prepared statements off, and the AWS session takes its region from `AWS_REGION`
- [x] `npm run check` imports `runtime.main` with only the `runtime` group and `backend.main` with only `server`, which now has `boto3`. Ruff, pyright and the pre-commit hook cover `runtime/`
- [x] `git diff` shows no change in `agentcore/` or `runtime/`
- [x] With `npm run dev` stopped, `uv run --env-file .env --isolated --only-group runtime python -m runtime.main` serves port 8080, and `{"operation": "health"}` posted to `/invocations` answers `{"healthy": true}`
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: The app keeps one run at a time

The largest phase.

Success criteria:

- [x] Test: a start is refused with a 409 naming what's going, during a dispatch, an evaluation and a working round. A round waiting for a review blocks neither a dispatch nor an evaluation
- [x] Test: two starts at the same moment, for two dispatches and for a dispatch with a round, leave exactly one going
- [x] Test: after five quiet minutes a new start goes ahead, and the old work is stopped with "The agent stopped answering". A quiet round stops with its evaluation. Work heard from in that time isn't stopped
- [x] Test: the five minutes count from a review when that is later than the agent's last word
- [x] Test: a start the agent didn't take leaves a stopped run or round with the reason, and the next start goes ahead. A review it didn't take is cleared, and the same proposal waits again
- [x] Test: a timeout leaves the run, the round or the review as it was
- [x] Test: a round that a handler stopped while the app was asking the agent stays stopped
- [x] Test: a run that fails stops only itself while another run is going, and a late finish can't finish a stopped run
- [x] Test: `work_run` refuses a run that isn't running, and `work_round` and `carry_round_on` a round that isn't open
- [x] Test: heartbeats go each minute while a run, a round or a resumed claim is worked, and stop when the work ends. One that fails doesn't stop the work
- [x] Test: a resume works beside a dispatch
- [x] Test: the app holds its lock and its transaction open for no call to the agent, and uses one connection for the request
- [x] Test: a run records the model the claim agent used, with and without `MODEL_NAME`
- [x] Test (stub models): a whole round, with the app creating it and recording its reviews, and the improver's tests otherwise unchanged
- [x] Vitest: a stopped run and a stopped round show their reason
- [x] The end-to-end tests pass with the app creating runs, rounds and reviews, with no test left waiting on another's work
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Live checks, last

On the free model, on the direct route with memory off, after one `npm run seed`. They need about 100 to 170 free requests, which fits a limit of 1,000 a day but not 50. If the key has the lower limit, they are spread over several days.

**As run on 2026-12-12:** not on Supabase. `npm run seed` drops everything in the hosted database, and the student's OK for that was still open, so these ran on a scratch SQLite database outside the repo, seeded fresh, with the claims' saved progress in memory. Sign-in and the judge were the end-to-end tests' stand-ins on localhost, so nothing needed the student's password and nothing was paid for. The app, the agent (through `runtime/main.py`), the context layer, the dashboard and the free model were the real ones. What that leaves for Supabase is in `docs/STATUS.md`.

Before starting:

- **Dana must be signed in** in the Playwright browser at `http://localhost:5173`. The password is the student's, so the student signs in by hand. If that isn't possible, the page checks are listed in `docs/STATUS.md` for the student to do.
- The five claims left waiting are CLM-1001, CLM-1007, CLM-1003, CLM-1008 and CLM-1011. The last three were held for sign-off on an earlier run. Free models vary. If fewer than two are held, the approval limit is lowered on the Settings page and one claim is worked again, and that is reported.

Checks:

- [x] A dispatch at N=3 works the five claims, and the records show exactly five
- [x] While it runs, starting an evaluation is refused on the dashboard, naming the dispatch
- [x] Signed in as Dana, one claim over the limit is sent back with a note and decided again. Its page shows both decisions and the note, checked through the Playwright MCP server
- [x] Another is signed off, which pays it once, and its thread has nothing left to do
- [x] An evaluation of the evaluation set's five tiny claims, at N=3, finishes and is scored
- [x] The agent answers its health check through `runtime/main.py`
- [x] The 21 claims set aside are back to `waiting`
- [x] The model calls and the spend of each run are reported from the records
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md` (with the Deployment section), `docs/PROCESS.md`, `docs/CODE_STANDARDS.md` and `docs/STATUS.md` describe the product as it now is, with the known gaps
- [x] `npm run check` passes, and the whole change passes a last review against `docs/CODE_STANDARDS.md`

## Known gaps to record in `docs/STATUS.md`

- A sign-off the agent never hears about pays, but the claim isn't saved to memory.
- A claim paid just before the agent dies isn't saved to memory, since memory now comes last.
- After the agent restarts mid-run, new starts are refused for up to five minutes.
- Not checked: anything on AWS, the transaction pooler, N=25 live, rounds live, and Windows.

## Committing

One commit at the end of each phase and one after the live checks, with this plan ticked off and `docs/STATUS.md` updated each time. The first commit takes in `docs/RUNTIME.md` and this plan. The uncommitted change to `labs/week3day4_lab1.ipynb` is the student's and is left out.
