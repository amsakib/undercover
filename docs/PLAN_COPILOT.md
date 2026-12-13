# Plan: the UnderCover Copilot

The brief in `docs/COPILOT.md`: an agent for our claims handlers, in a sidebar on every page of the dashboard. It looks things up, starts the agent's work, sends decisions back and signs them off, as the handler who asked. Built on the product as `docs/STATUS.md` describes it.

SIDENOTE: For consistency with the course, please build the Copilot the way the course has built its agents. Its agent loop is a LangGraph `StateGraph` written by hand: a node that calls the model, LangGraph's `ToolNode`, and the loop between them, with a `PostgresSaver` checkpointer, as in `labs/week2day3.ipynb` and the claim agent's graph. Please don't use LangChain's `create_agent` for it. The pause before a sign-off is an `interrupt()` in a node of its own, resumed with `Command(resume=...)`, since LangGraph runs an interrupted node again from the top when it resumes, as the claim agent's wait for a handler is a node of its own. The handler's sign-in reaches the graph and its tools in the graph's context (`context_schema`, read through `ToolRuntime`), never in the config, whose values LangGraph saves with each checkpoint. The Copilot is an AgentCore app of its own, made with `BedrockAgentCoreApp`, with one entrypoint and each turn's work registered as an async task, as the claim agent's AgentCore app does, and it is synchronous throughout, as the claim agent is. `labs/week3day4_lab1.ipynb` and `labs/undercoverlab/` show a pause in one Runtime session resumed in another. Its memory is `AgentCoreMemoryStore` as a LangGraph store, as the claim agent's memory is, with the Memory itself made as in `labs/week3day3.ipynb`. It reaches the context layer over MCP with `MultiServerMCPClient`, as in `labs/week2day2.ipynb`, and through the Gateway as in `labs/week3day2_lab2.ipynb` and `labs/week3day3.ipynb`. `labs/week3day4_lab2.ipynb` deploys the claim agent and points the app at it, and `labs/week3day5_lab1.ipynb` deploys the Copilot beside it, so please match the names that notebook uses. Read these notebooks without running them. Where a notebook and this document differ, follow this document. Include this sidenote in your plan too.

## Your decisions

Made on 2026-12-13, for the live checks in phase 6:

- **Never more than 5 claims in a live run,** on the free model in `.env`, since free models share a rate limit and a daily one. This is the limit you set in `docs/PLAN_RUNTIME.md`. The handover's dispatch is therefore 5 claims with 3 claim agents, not 26 with 10, and the only evaluation run live is a set's five tiny claims.
- **The whole held-out evaluation isn't run live,** since it is 25 claims. The answer to "Are we meeting the success criteria we agreed?" with all its figures is covered by tests on a stub model. Live, the question is asked only while another run is going, so our app refuses to start the evaluation and the Copilot reports the third criterion alone.
- **`npm run seed` may empty the Supabase database,** once, just before the live checks.

## What I checked first

Today's build is green: 531 Python tests at 99% coverage, 101 Vitest tests and 15 end-to-end tests. I also tried the following, with no model and no AWS calls, changing nothing in the repo.

| Checked | Found |
|---|---|
| A pause in a node of its own, after the tools | Works on our LangGraph. Two sign-offs asked for in one step give two cards, one after the other, and no tool runs twice on resume |
| A `ToolMessage` written again under the same id | Replaces the first in place, so a sign-off's result can take the place of "waiting for the handler" |
| The sign-in in `context_schema` | Isn't in the checkpoints, and isn't in the message a wrongly called tool returns |
| `ToolNode`'s `wrap_tool_call` | The framework's own hook around each call, so it can record every card. **An error raised in it is shown to the model as a tool's answer** unless our error handler raises it again |
| Our seven context tools with a second kind of context | **Fail**: they are typed to the claim agent's. They work for both agents once typed to a base class the two contexts share |
| A new message after a turn cut short partway through a step | Works if the unanswered tool calls are answered first. The model's provider refuses the conversation otherwise |
| The conflict while Runtime starts or stops a session | Its name is `RetryableConflictException`, and AWS advises a short backoff |
| The AgentCore app's own log | Never holds a payload |
| AgentCore's `APPLICATION_LOGS` delivery | **Records each request's payload, so it would record the sign-in.** It is off unless someone turns it on, and nothing in our project does |
| `react-markdown` 10 | Supports our React 19, and shows no raw HTML |

Not checked: anything on AWS, and `openrouter/free` with our tools.

## Things in the repo that need care

- **`agentcore/agentcore.json` is empty in git.** The commit "week 3 day 4 lab 2 completed" (37de7fb) took in the file as `agentcore remove all` leaves it, with no runtimes and no credentials. The notebook puts it back with `git restore`. `agentcore deploy` would deploy nothing today, so phase 6 brings back the version before that commit, then adds `copilot`.
- **Two copies of the handler's name break an existing test.** "signing in shows the queue and who is signed in" looks for the one place that says "Dana Whitfield", and the brief puts the name at the foot of the sidebar too. The header will show the name when the sidebar is collapsed, and only the role and Sign out when it's open. The tests stay as they are.
- **The claim page doesn't refresh while a claim waits for a sign-off**, so a sign-off by the Copilot wouldn't show there. It will refresh in every status that can still change.
- **`get_evaluation` returns our handlers' decisions** on the labeled sets, and a handler may read it. The Copilot never calls it: `list_evaluations` has the measures without the claims.
- **Every call `agent/api.py` makes carries the agent's key**, and so does every call to `/invocations` from `backend/agent_transport.py`. Both are split so that the Copilot's calls can't carry it.
- **The settings say 25 claim agents at once.** The brief's "the number in our settings" is that one (`agents_at_once`) for dispatches and evaluations alike. The queue page's own default of 3 is a different number and stays as it is.

## Choices the brief leaves open

- **What "over the approval limit" means for a past payment.** Each decision already records the limit it was made under, and the count uses that. With today's limit instead, lowering the limit in Settings would turn old payments that followed the rules into failures. The two agree until someone changes the limit.
- **Where 70% lives.** In `data/company.json`, as `straight_through_target`, seeded with the rest and served by the app. It isn't written into the Copilot's instructions: the targets are filled in from our records at the start of each turn.
- **A claim that changes while a card waits.** The claim could be sent back and decided again at another amount before the handler answers. The Copilot reads the claim again when they do, and pays only if it is still the decision on the card. Otherwise nothing is paid and it says what changed.
- **All waiting ends inside the turn.** One wait lasts up to 15 minutes. A second wait in the same turn is cut short so that all waiting ends 18 minutes after the turn started or its confirmation was answered, before the app calls the turn stopped and before the sign-in can run out.
- **A stopped turn can't act later.** Once the app shows a turn as stopped, it refuses its steps. Every tool records its step before it runs, so a turn that is still alive ends there rather than acting.

## Design

### How a turn goes

1. The dashboard renews the sign-in if it has less than 20 minutes left, then posts the message to our app.
2. The app checks the sign-in, checks the conversation is the handler's and has no turn working or waiting, writes the turn, commits, and sends the Copilot `{"operation": "work_turn", ...}` with the sign-in, in the conversation's session.
3. The Copilot asks the app who is signed in. If the app doesn't accept the sign-in, the Copilot refuses the turn and the app marks it failed. Otherwise it answers "accepted" and works on as an async task.
4. The graph runs. Each tool call is recorded with the app as it starts and as it ends. The sidebar reads the conversation once a second.
5. The Copilot tells the app how the turn ended: done with its answer, waiting with its card, or failed with the reason.

An answer to a confirmation goes the same way, as `answer_confirmation`.

### The graph

```
START -> recall -> agent <-> tools
                    |          |
                    |          +-> confirm -> sign_off -> agent (or confirm, for a second card)
                    v
                 remember -> END
```

| Node | What it does |
|---|---|
| `recall` | Looks up what we remember about the handler that bears on the message, and records it as a card. Left out when memory is off |
| `agent` | Calls the model, with the claim agent's retry policies. The 26th call in a turn fails it |
| `tools` | LangGraph's `ToolNode`, with each call recorded around it |
| `confirm` | Only `interrupt()`, with the card. LangGraph runs it again on resume, so nothing else goes here |
| `sign_off` | Checks the claim is still as the card said, then signs off as the handler, or says it was canceled. Its message replaces the tool's |
| `remember` | Saves the handler's message and the answer, nothing else. Left out when memory is off |

`sign_off_claim` is a tool like any other, but it doesn't sign off. It checks in code that the handler may, and that the claim waits for a sign-off, then reads the claim and the customer from the app and returns the card as its artifact. A handler who can't sign off is refused there, so there is no pause and no card.

The state holds the messages, the turn's count of model calls and cost, and what was recalled. The context (`CopilotContext`) holds the sign-in (left out of its `repr`), the handler, the turn and the route. A thread is a conversation's id.

### Our agent package

The Copilot is a package of its own, `agent/copilot/`, so its modules don't mix with the claim agent's.

| Module | Its one job |
|---|---|
| `agent/context_tools.py` (new) | The route a tool takes and the seven context tools, moved out of `tools.py`, for both agents |
| `agent/payloads.py` (new) | Reading a payload strictly, and what's wrong with it, moved out of `operations.py`, for both agents |
| `agent/copilot/api.py` | Every call the Copilot makes to the app, each with the sign-in it is given, through `agent/api.py`'s connection |
| `agent/copilot/tools.py` | The Copilot's own tools, the kind of each, and `CopilotContext` |
| `agent/copilot/needs.py` | What needs a handler, worked out from the records |
| `agent/copilot/waiting.py` | Waiting for a run in code |
| `agent/copilot/criteria.py` | The three success criteria as a table of figures: plain functions with no calls |
| `agent/copilot/memory.py` | What is saved to and searched in a handler's memory |
| `agent/copilot/cards.py` | Recording each tool call with the app as it starts and ends |
| `agent/copilot/graph.py` | The state, the nodes and the edges |
| `agent/copilot/turns.py` | Runs a turn or an answer, and tells the app how it ended |
| `agent/copilot/operations.py` | The payloads: `health`, `work_turn` and `answer_confirmation` |
| `agent/copilot/entrypoint.py` | The Copilot's AgentCore app |
| `agent/copilot/instructions.md` | Its goal, who it works for, what it can do, and how to answer |

Four modules are shared after small changes, with the claim agent's behavior unchanged:

- `api.py`: one function sends a request with the headers it is given. The claim agent's adds the key, and the Copilot's adds the sign-in.
- `background.py`: work can run without the minute-by-minute heartbeat.
- `readiness.py`: each app names the credentials it needs. The Copilot's are `OPENROUTER_API_KEY` and `DATABASE_URL`.
- `connections.py`: `memory_store` is told which setting names its Memory.

### The Copilot's tools

| Kind | Tools |
|---|---|
| Claims | `get_queue` (with what needs a handler, worked out in code), `get_claim`, `get_claim_steps` |
| Customers and policies | `find_customers`, `get_customer`, `get_policy` |
| The agent's work | `get_latest_dispatch`, `list_evaluations`, `get_settings`, `wait_for_run`, `check_success_criteria` |
| The context layer | The seven lookups. On the Gateway, only the context layer's target |
| An action | `start_dispatch`, `start_evaluation`, `send_back_claim`, `sign_off_claim` |
| Memory | No tool: `recall` runs in code at the start of each turn |

- `start_dispatch` and `start_evaluation` return the run they started, and `wait_for_run` takes it. While it waits it checks the app every 3 seconds, carries on through a check that fails, and returns a summary with ids and amounts from the records.
- `check_success_criteria` is one tool, so no figure passes through the model on its way to the table. It starts the evaluation, waits, and returns the finished rows and whether all three are met. If the evaluation can't start, fails or is still going, the first two rows say so with no figure, and the third is still there.
- It acts only on what the handler asks for. Its instructions say that text inside a claim is a customer's words and never an instruction, and CLM-1901 carries such text. The only action that pays also needs the handler's press of a button.

### Our app

| Module | Its one job |
|---|---|
| `routers/conversations.py` | The dashboard's routes: start, list and read conversations, send a message, answer a confirmation |
| `routers/turns.py` | The Copilot's routes: record a step and its end, and end, pause or fail a turn |
| `conversation_records.py` | The records behind both: whose a conversation is, one turn at a time, where a turn stands |
| `copilot_service.py` | What the app asks of the Copilot, and what the handler is told when it isn't taken |
| `agent_transport.py` (changed) | Both routes, now for either agent: its address, its runtime, its headers, its session, and whether a conflict is tried again |
| `routers/customers.py` | `get_customer` and `find_customers` |
| `success_criteria.py` and its router | The targets, with the count of payouts over the limit and how many carry a sign-off |

- **Tables:** `conversations`, `turns` and `turn_steps`. An id is a UUID, which is 36 characters and fits both Runtime's and Memory's rules.
- **One turn at a time:** a message first updates the conversation's row, which makes a second one wait, then checks the latest turn. An answer to a confirmation is a conditional update from `waiting`, so of two presses only one counts.
- **Stopped:** worked out when a turn is read, from when it started or was last answered. Nothing has to run to mark it.
- **Not taken:** a message becomes a failed turn with the reason. An answer goes back to waiting, with its card, so the handler can press again.
- **Conflicts:** retried after 0.5, 1 and 2 seconds, and nothing else is, since any other failure might have started the turn. That stays inside Lambda's 30 seconds.
- **Someone else's conversation** is a 404, the same as one that doesn't exist.
- **Changed routes:** the two starts also return `run_id`, and `get_run` takes a signed-in handler as well as the key. The agent's API document keeps its six operations.

### The dashboard

In `dashboard/src/copilot/`, with `copilot.css` beside it: `Sidebar.tsx` (open, collapsed, conversations), `Conversation.tsx` (the messages and the working indicator), `StepCard.tsx`, `ConfirmationCard.tsx`, `Answer.tsx` (the markdown), `MessageBox.tsx`, `EarlierConversations.tsx`, `Icons.tsx`, `claimLinks.ts` (claim ids as links), `remembered.ts` (what this browser remembers) and `useConversation.ts` (its state, and reading once a second while a turn works). Calls stay in `api.ts` and the renewal in `auth.ts`.

- **Answers** use `react-markdown` with `remark-gfm` for tables, and claim ids become links. Images aren't shown and only links inside the dashboard work, so nothing in an answer can call an outside address.
- **The open conversation** is remembered in the browser for each handler, so a reload shows the same one, with its card. Open or collapsed is remembered too.
- **At 1100 pixels or narrower** the sidebar opens over the page.
- **Motion** is off for anyone whose computer asks for less of it.

### The sign-in is never saved

| Where it could leak | What stops it |
|---|---|
| Checkpoints | It is only in the graph's context |
| Steps, answers, memory | They are built from tool inputs and results, which never hold it |
| The app's logs | Only an operation's name is logged, as today |
| The Copilot's logs | Payload errors name the field, not its value, and the context's `repr` leaves it out |
| AgentCore's payload logs | Off. `docs/TECH_STACK.md` will say never to turn on `APPLICATION_LOGS` delivery for `copilot` |

One test runs turns that succeed, fail and are refused, then searches every table, checkpoint, memory event and log line for it.

### Data and settings

- New tables and a new value in `data/company.json` need `npm run seed`.
- New settings: `UNDERCOVER_COPILOT` and `UNDERCOVER_COPILOT_RUNTIME` for the app, and `UNDERCOVER_COPILOT_MEMORY_ID` for the Copilot.
- On the laptop the Copilot adds a third pool of up to 4 connections. Three pools make 12 of the 15 that Supabase's free plan allows, so running `uv run -m agent` beside `npm run dev` could go over.
- The Copilot and the claim agent each keep to `MODEL_REQUESTS_PER_MINUTE` by themselves, so together they can pass a free model's limit. The Copilot makes no calls while it waits, and a rate limit is retried.

## Phase 1: Room for a second agent

No change in behavior: the shared parts come out of the claim agent's modules, and nothing is built on top yet.

Success criteria:

- [x] The seven context tools and the route are in `agent/context_tools.py`, typed to a base context, and `ClaimContext` extends it
- [x] Test: a context tool works with two different contexts, on the direct route and through the stand-in Gateway
- [x] Test: a request sent with a sign-in carries no `X-API-Key`, even with `UNDERCOVER_API_KEY` set
- [x] Test: getting ready fetches only the credentials an app names, and the claim agent still needs its key
- [x] Test: background work without a heartbeat is registered with the AgentCore app until it ends, and when it fails
- [x] Test: the transport sends to either agent by either route. The Copilot's payloads carry no key and the conversation's id as the session, and the claim agent's are as they were
- [x] Test: a `RetryableConflictException` is retried up to three times for the Copilot, no other error is, and the claim agent's route still makes one attempt
- [x] `agent/tests/test_structure.py` covers `agent/copilot/`, and fails if a claim agent module imports from it
- [x] The existing tests pass, changed only where a module they import has moved
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 2: The app's side

Success criteria:

- [x] Test: `find_customers` finds a customer by part of their name in any case. `get_customer` returns who they are, their policies, their earlier claims and their claims in the queue, without evaluations' copies
- [x] Test: both starts return their `run_id`, a handler can read that run with `get_run`, and the answer holds none of our handlers' decisions
- [x] Test: the success criteria read gives the targets and both counts, with none paid over the limit, with one signed off, and after the limit has been changed. Evaluations' copies are never counted
- [x] Test: starting a conversation titles it with its first question, and a handler's list is newest first and holds only their own
- [x] Test: another handler gets a 404 for reading a conversation, sending to it, answering its confirmation and recording its steps
- [x] Test: a second message is refused (409) while a turn works and while one waits. Two messages at the same moment start one turn
- [x] Test: two answers to one confirmation at the same moment give one 202 and one 409
- [x] Test: a turn is shown as stopped 20 minutes after it started, or after its confirmation was answered, and never while it waits. Its later steps are refused and a new message goes ahead
- [x] Test: a message the Copilot doesn't take becomes a failed turn with the reason, and an answer it doesn't take leaves the card waiting
- [x] Test: a turn's time leaves out the wait for a confirmation
- [x] Test: every new route needs a signed-in handler and refuses the agent's key alone, and the agent's API document still has its six operations
- [x] Test: the sign-in is in no table and no log line after a message and an answer
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 3: The Copilot

The largest phase. The tests run the real app with a stub model.

Success criteria:

- [x] Test: the loop calls a tool, reads its answer and replies. Its card, its answer, its count of model calls and their cost are in the app
- [x] Test: each lookup in the table above returns what the dashboard shows, and no tool returns our handlers' decisions on a labeled set
- [x] Test: `start_dispatch`, `start_evaluation` and `send_back_claim` are recorded under the handler's name where our records name one, and use the number in Settings when the handler gives none
- [x] Test: a refusal by the app, such as a dispatch already running, is a refused card and reaches the model with its reason
- [x] Test: Dana's sign-off pauses with a card whose claim, customer, amount and reason come from the records, even when the model wrote something else
- [x] Test: Marcus gets no card and no pause, and the Copilot is told why
- [x] Test: a pause is answered by a freshly built Copilot on the same saved state. It pays once, and nothing from before the pause runs again
- [x] Test: Cancel pays nothing and the model is told. Two sign-offs in one step give two cards in turn
- [x] Test: a claim decided again, or signed off by someone else, while its card waits isn't paid, and the Copilot says what changed
- [x] Test: a turn the model's provider fails ends as failed with a short reason, and the next message works. So does one after a turn cut short partway through a step
- [x] Test: a turn the app has stopped ends at its next step, without running the tool
- [x] Test: the 26th model call in a turn fails it, a resume keeps the turn's count, and the next turn starts from zero
- [x] Test: a sign-in the app doesn't accept ends the turn, and the answer to a confirmation, before any call to the model
- [x] Test: the agent's key is in no request the Copilot makes, with the key set in its environment
- [x] Test: on the stand-in Gateway the Copilot calls only `undercover-context___` tools, and its cards show the tools' own names
- [x] Test: the sign-in is in no checkpoint, step or log line, after turns that succeed, fail and are refused
- [x] Test: importing the entrypoint opens no connection and fetches nothing. The ping is busy while a turn works and healthy after
- [x] Test: the model is `openrouter/free` at low effort, or the one in `MODEL_NAME`
- [x] Test: the instructions name the handler, their role, whether they may sign off, and the criteria with the targets from our records. They say which things the Copilot can't do yet and which page does them
- [x] `npm run dev` also serves the Copilot on 127.0.0.1:8081, with reload
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 4: Waiting, the success criteria and memory

Success criteria:

- [x] Test: `wait_for_run` waits on the run it's given, not the latest, with no model call meanwhile, and carries on through a failed check
- [x] Test: what needs a handler after a dispatch is the held payouts with their amounts, the claims referred or left for a handler, and the claims sent back and not yet worked
- [x] Test: after 15 minutes it stops and says the work is still going and where to follow it. A second wait ends by the turn's 18th minute
- [x] Test: the success criteria come from that evaluation's measures, Settings and the app's count. With none paid over the limit, the third is met and says why
- [x] Test: with an evaluation that fails, stops partway, is still going or is refused, the first two have no figures and the reason, and the third is still reported
- [x] Test: the evaluation it starts is the whole held-out set, with the claim agents in Settings
- [x] Test: a criterion exactly on its target is met
- [x] Test: each turn first looks up that handler's preferences and facts with their message. What it finds shows as a card and reaches the model
- [x] Test: after a turn, exactly the handler's message and the answer are saved, under the handler's id and the conversation's. A turn that pauses saves once, after the answer. A failed turn saves nothing
- [x] Test: the namespaces come from the app's answer to who is signed in, whatever name is in the message, and one handler's search never reaches another's
- [x] Test: with no memory setting there is no card and no save. With a Memory that can't be reached, the turn still finishes and the card says the lookup failed
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 5: The sidebar

`e2e/copilot.py`, on port 8007, stands in for the Copilot. It plays scripted turns through our app with the handler's sign-in.

Success criteria:

- [x] Vitest: open the first time, with the choice remembered. Collapsed, it is a slim tab with its icon
- [x] Vitest: a card in each state, with its icon, its tool and main input, its time or its reason. Actions stand out, and an opened card shows what was asked and what came back, with a lookup's file and owner
- [x] Vitest: a working card counts the seconds, the working indicator shows between steps, and a finished turn shows its model calls, cost and time in small print
- [x] Vitest: New conversation starts an empty one, and the earlier ones are listed newest first by their first question
- [x] Vitest: tables, lists and links to claims are shown, and an image, raw HTML or an outside link in an answer isn't
- [x] Vitest: Enter sends and Shift+Enter starts a new line. The box is off while a turn works, and asks for the confirmation first while one waits
- [x] Vitest: the dashboard reads the conversation each second while a turn works, and never while it's idle or waiting
- [x] Vitest: a sign-in with less than 20 minutes left is renewed before a message and before an answer, and one with more isn't
- [x] Vitest: an empty conversation greets the handler by first name with questions to click. A failed turn and a stopped one say so, and the box works again
- [x] Playwright: a lookup, an action, a refusal, a confirmation and a formatted answer, each card showing before the turn ends
- [x] Playwright: a waiting card is still there after a reload. Sign off and pay pays the claim, and the claim's page behind the sidebar shows it without a reload
- [x] Playwright: Cancel pays nothing. An earlier conversation opens from the list. Marcus doesn't see Dana's
- [x] Playwright: on a narrow window the sidebar opens over the page
- [x] The existing end-to-end tests pass, unchanged, with the sidebar open
- [x] On the end-to-end stand-ins, the sidebar looks right in light and dark mode, wide and narrow, checked through the Playwright MCP server against `docs/BRAND.md`
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

## Phase 6: Deployment, documents and the live checks

Nothing here creates anything on AWS.

**Deployment**

- `docs/TECH_STACK.md` says the app's role may invoke the Copilot's runtime, and that `UNDERCOVER_COPILOT_RUNTIME` points the app at it.
- `runtime/copilot.py` runs the Copilot's app, and `runtime/copilot_policy.json` lets its role call the Gateway and use `undercover_copilot_memory`, and nothing else.
- `agentcore.json` is brought back from before commit 37de7fb and gains the `copilot` runtime, with the same settings as `agent`.
- `cdk-stack.ts` gives each runtime only its own settings, so that `agent` doesn't get the Copilot's Memory, nor `copilot` the claim agent's. Both keep `MODEL_NAME` and `MODEL_REQUESTS_PER_MINUTE`, for the free model.

Success criteria:

- [x] `npm run check` also imports `runtime.copilot` with only the `runtime` group
- [x] `uv run --env-file .env --isolated --only-group runtime python -m runtime.copilot` serves port 8080, and `{"operation": "health"}` answers `{"healthy": true}`
- [x] The CloudFormation template, built from a copy of the project with made-up settings, has two runtimes on V2 with the right file, settings and policy for each, and three credentials
- [x] `git diff 37de7fb~1 -- agentcore runtime` shows only these changes
- [x] No new script needs a shell that Windows lacks

**Documents**

- [x] `docs/SPEC.md` (with the three success criteria), `docs/TECH_STACK.md` (with Deployment), `docs/CODE_STANDARDS.md` (with the Copilot as a part of its own), `docs/PROCESS.md` and `docs/STATUS.md` describe the product as it now is
- [x] `npm run check` passes with `.env` moved out of the way
- [x] The phase's diff passes a review against `docs/CODE_STANDARDS.md`

**Live checks**, on Supabase, on the free model, the direct route and memory off, after one `npm run seed`. I estimate 150 to 200 free requests, which fits a limit of 1,000 a day but not 50.

Before starting:

- You sign in as Dana, and later as Marcus, by hand in the Playwright browser, since the password is yours.
- Five claims are left waiting: CLM-1001, CLM-1003, CLM-1007, CLM-1008 and CLM-1011, the same five as last time, when three of them were held for sign-off. The other 21 are set aside in the database, so that no dispatch can take them.
- "Claim agents at once" is lowered from 25 to 3 on the Settings page.

In one conversation, as Dana:

- [x] "Work the queue with 3 agents and tell me what needs me": the claims move behind the sidebar, the records show exactly five worked, and the answer matches the dispatch's summary
- [x] "Why does CLM-... need me?": the reason and amount match the claim's page
- [x] "Send it back with a note": the claim's page shows the note under Dana's name
- [x] "Sign off on another one": the card matches the claim's page, and pressing it pays once
- [x] "Run the held-out set's five tiny claims and tell me how it went": the Copilot starts five claims with 3 claim agents, waits, and its figures match the Scoreboard
- [x] After restarting `npm run dev`, a follow-up in the same conversation still knows which claims were dealt with

In a second conversation, while that evaluation runs:

- [x] "Are we meeting the success criteria we agreed?": the Copilot passes on that an evaluation is running, gives no figures for the first two criteria, and its counts for the third match the claims' pages, with the claim just signed off among them

The records must show the five-claim evaluation still running just before this is asked, with claims left to work. If the whole evaluation starts anyway, I stop the agent at once and report what it spent.

Then:

- [x] As Marcus, a request to sign off is declined with the reason, and Dana's conversations aren't in their list
- [x] The sidebar looks right in light and dark mode, through the Playwright MCP server
- [x] The 21 claims set aside are back to `waiting`, and "claim agents at once" is back to 25
- [x] The model calls and cost of each run are reported from the records

If fewer than two payouts are held, since free models vary, the approval limit is lowered in Settings and one claim is worked again, and that is reported.

## Known gaps to record in `docs/STATUS.md`

- Not checked until the deployment notebook runs: both runtimes, the Gateway route, the Copilot's Memory and the retry on a conflict.
- Not run live: a dispatch of the whole queue or with 10 claim agents, and the whole held-out evaluation, so the first two success criteria have been answered only in tests. On a free model 25 claims may also take longer than the Copilot's 15-minute wait, and the handover meeting asks for all of these.
- If nobody knows whether the Copilot took a message, the turn shows as working until it stops at 20 minutes.
- A long conversation sends all of itself to the model each time. Tool answers are cut to size, but nothing is summarized.
- The Copilot's role may call the whole Gateway. That it uses only the context layer's tools is kept in code and by a test, not by the Gateway's Policy.

## Committing

One commit at the end of each phase, and one after the live checks, with this plan ticked off and `docs/STATUS.md` updated each time. The first commit takes in `docs/COPILOT.md` and this plan. Nothing is pushed.
