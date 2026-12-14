# UnderCover

AI agents that process travel insurance claims, with people in charge of the money.

UnderCover Travel Insurance is a fictional insurer. Its claims handlers used to work a queue by hand. This project gives them a claims platform: agents decide the routine claims, code enforces the rules, and a handler signs off large payouts. All customers, claims and documents in this repo are invented.

## What it does

- **Decides claims.** A claim agent reads the claim, the policy, the customer's history and the relevant sections of the policy wording, then approves, declines or refers it, with a written reason.
- **Works a queue in parallel.** A dispatcher with no model in it runs many claim agents at once and records the cost and time of every claim.
- **Keeps humans in control.** Payouts over the approval limit ($1,000 by default) wait for a senior handler, who can sign off or send the claim back with a note.
- **Survives restarts.** Agent progress is checkpointed in Postgres, a waiting approval can be resumed later, and nothing is decided or paid twice.
- **Defends against prompt injection.** A second model reads each claim for hidden instructions before the claim agent sees it.
- **Measures itself.** Evaluations run against two labelled claim sets, a judge model grades the explanations, and the Performance page compares evaluations.
- **Improves with approval.** An improver agent proposes changes to the claim agent's configuration. A handler approves each one, and code keeps it or rolls it back based on a held-out set.
- **Has a Copilot.** A chat sidebar on every page looks things up, starts work and signs off payouts as the signed-in handler, only after they confirm.

## Screenshots

These show the real dashboard and backend on invented sample data, with scripted stand-ins in place of the models and sign-in. The decisions, times and costs are illustrative, not measured results.

**Claims queue:** every claim with its status and decision, and the payouts that need a sign-off.

![Claims page with three payouts held for sign-off and a finished dispatch](docs/screenshots/claims.png)

**One claim:** the decision, its reason and calculation, and the agent's timeline.

![Claim page with an approved payout, its calculation, the policy and the timeline](docs/screenshots/claim.png)

**Copilot:** signs off a payout only after the handler confirms.

![Copilot sidebar asking the handler to confirm a sign-off](docs/screenshots/copilot.png)

## Architecture

```mermaid
flowchart LR
    H[Claims handler] --> D[Dashboard<br/>React]
    D --> B[Backend<br/>FastAPI]
    D -. sign-in .-> S[(Supabase Auth)]
    B --> DB[(Postgres or SQLite)]
    B --> A[Claim agent, dispatcher<br/>and improver]
    B --> C[Copilot]
    A --> B
    C --> B
    A --> X[Context layer<br/>MCP server]
    C --> X
    A --> M[Models on OpenRouter]
    C --> M
```

The backend owns the records and the rules: payout calculation, approval limits, the audit record and one run at a time. The agents reach it only through its API. On AWS they can go through the AgentCore Gateway instead, so a policy outside the agent's code also limits what it can pay.

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.12+, FastAPI, SQLAlchemy Core |
| Agents | LangGraph, LangChain, MCP |
| Models | OpenRouter (`openai/gpt-6-luna` by default, free models supported) |
| Frontend | React, TypeScript, Vite |
| Data and sign-in | Supabase (Postgres and Auth), SQLite for local use |
| Observability | Langfuse |
| Deployment | AWS Lambda and Bedrock AgentCore, or Render |
| Quality | pytest, Vitest, Playwright, Ruff, Pyright, ESLint |

## Repository layout

| Folder | What is in it |
|---|---|
| `backend/` | API, records, payout rules, evaluation scoring |
| `agent/` | Claim agent, dispatcher, improver and Copilot |
| `context/` | MCP server with the policy wording, claims manual, plans and glossary |
| `dashboard/` | React app for handlers |
| `data/` | Invented customers, policies, claims and evaluation sets |
| `runtime/`, `agentcore/` | Entry points and CDK code for AgentCore Runtime |
| `deploy/` | AWS deployment script |
| `e2e/` | Playwright tests, with stand-ins for the outside services |
| `docs/` | Requirements, plans and build status |

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node (22.22.2+, 24.15+ or 26+), an [OpenRouter](https://openrouter.ai) key and a [Supabase](https://supabase.com) project for sign-in.

1. Install:

   ```bash
   uv sync
   npm install
   ```

2. In Supabase Auth, create a user with a password for each email in [data/handlers.json](data/handlers.json). The project must sign tokens with asymmetric keys.

3. Create `.env` in the root:

   ```bash
   OPENROUTER_API_KEY=
   VITE_SUPABASE_URL=
   VITE_SUPABASE_PUBLISHABLE_KEY=
   UNDERCOVER_API_KEY=            # any long random string
   DATABASE_URL=                  # optional: Supabase session pooler. Without it, SQLite
   MODEL_NAME=                    # optional: for example a free model
   MODEL_REQUESTS_PER_MINUTE=     # optional: for example 18 on a free model
   LANGFUSE_PUBLIC_KEY=           # optional
   LANGFUSE_SECRET_KEY=           # optional
   LANGFUSE_BASE_URL=             # optional
   ```

   Leave out the optional lines you don't use.

4. Start everything:

   ```bash
   npm run dev
   ```

5. Open http://localhost:5173 and sign in. Dana Whitfield is the senior handler, the only one who can sign off payouts over the limit.

Without `DATABASE_URL`, agent progress is kept in memory and is lost on restart. `npm run seed` resets the database and deletes its records.

## Tests

```bash
npm run build   # needed once: some backend tests serve the built dashboard
npm run check
```

This runs formatting, linting, type checks, unit tests and end-to-end tests. It needs no `.env`, Supabase, Langfuse or OpenRouter.

## Deployment

### AWS

[deploy/aws_deploy.py](deploy/aws_deploy.py) creates the whole setup, and can be run again to update it.

| Part | Runs on |
|---|---|
| Backend and dashboard | Lambda, with a public Function URL |
| Context layer | Lambda, with a Function URL that needs IAM |
| Claim agent and Copilot | Bedrock AgentCore Runtime, each with its own Memory |
| Agent tools | AgentCore Gateway, with a Cedar policy that refuses payments over $1,000 |
| Records | Your Supabase database |

You need AWS credentials with a default Region, uv, npm and the AgentCore CLI (`npm install -g @aws/agentcore`). In `.env`, `DATABASE_URL` is required here and must be the Supabase session pooler on port 5432. Set `MODEL_NAME` to use a model other than the paid default.

```bash
uv run --env-file .env deploy/aws_deploy.py up       # create or update
uv run --env-file .env deploy/aws_deploy.py status   # list what exists
uv run --env-file .env deploy/aws_deploy.py down     # delete the deployment
```

- AWS charges for some of these resources. Set a budget or spend limit first, and run `down` when you finish.
- `up` creates missing tables and loads the sample data if the database has no claims. It leaves existing records alone unless you add `--seed`, which **deletes every record** and loads the sample data.
- `down` also deletes what the Memories learned, and leaves Supabase as it is. Add `--bootstrap` to remove the CDK bootstrap too, if no other stack needs it.

### Render

[docs/RENDER.md](docs/RENDER.md) puts the app and both agents on Render's free plan, without the Gateway, its policy or the Memories.

## Further reading

- [docs/STATUS.md](docs/STATUS.md): what is built, what was checked live and the known gaps
- [docs/SPEC.md](docs/SPEC.md): the original requirements
- [docs/TECH_STACK.md](docs/TECH_STACK.md): technical decisions

## Credits

Built by Asir Mosaddek Sakib, working with coding agents, during Ed Donner's course *AI FDE: The Forward Deployed Engineer & Agentic AI Architect*. The UnderCover scenario, the product briefs, the seed data, the starting code and the AWS deployment steps come from [the course repository](https://github.com/ed-donner/undercover) by Ed Donner. Some briefs and plans in `docs/` mention course notebooks that are not included here.
