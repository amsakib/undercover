# Deploying UnderCover on Render

This puts the whole product on Render's free plan in one go: the app, the claim agent and the Copilot. It combines the free-route notebooks `labs/week3day2_lab2free.ipynb`, `labs/week3day4_lab2free.ipynb` and `labs/week3day5_lab1free.ipynb`, which build it up over three days. `labs/week3day2_lab1free.ipynb` is about guardrails and deploys nothing; its check is already in the agent.

In place of three forms, you use one `render.yaml` file, which Render calls a Blueprint. No product code changes.

| Service | What runs in it | Health check |
|---|---|---|
| `undercover-fde-app` | The backend and the dashboard | `/api/health` |
| `undercover-fde-agent` | The claim agent and the improver, with the context layer beside them | `/ping` |
| `undercover-fde-copilot` | The Copilot, with a context layer of its own | `/ping` |

Supabase stays as it is, with your existing claims, decisions and sign-ins. The Gateway, its Policy and both Memories exist only on AWS. Without them the agents call the app directly and work without a memory, and the app still holds payouts over the approval limit for sign-off.

## Step 1: Connect GitHub to Render

1. Sign up at [dashboard.render.com/register](https://dashboard.render.com/register) with GitHub.
2. When GitHub asks, give Render access to your `undercover` repository.

## Step 2: Add `render.yaml`

Save this as `render.yaml` in the root of the repository:

```yaml
services:
  - type: web
    name: undercover-fde-app
    runtime: python
    plan: free
    region: singapore
    branch: main
    autoDeployTrigger: "off"
    buildCommand: uv sync --frozen --only-group server && npm ci --ignore-scripts && npm run build
    startCommand: uv run --no-sync uvicorn backend.main:app --host 0.0.0.0 --port $PORT
    healthCheckPath: /api/health
    envVars:
      - key: WEB_CONCURRENCY
        value: "1"
      - key: MODEL_NAME
        value: nvidia/nemotron-3.5-super-vl:free
      - key: UNDERCOVER_AGENT
        value: https://undercover-fde-agent.onrender.com
      - key: UNDERCOVER_COPILOT
        value: https://undercover-fde-copilot.onrender.com
      - key: DATABASE_URL
        sync: false
      - key: VITE_SUPABASE_URL
        sync: false
      - key: VITE_SUPABASE_PUBLISHABLE_KEY
        sync: false
      - key: UNDERCOVER_API_KEY
        sync: false

  - type: web
    name: undercover-fde-agent
    runtime: python
    plan: free
    region: singapore
    branch: main
    autoDeployTrigger: "off"
    buildCommand: uv sync --frozen --only-group runtime --only-group context
    startCommand: uv run --no-sync python -m context & uv run --no-sync uvicorn agent.entrypoint:app --host 0.0.0.0 --port $PORT
    healthCheckPath: /ping
    envVars:
      - key: WEB_CONCURRENCY
        value: "1"
      - key: MODEL_NAME
        value: nvidia/nemotron-3.5-super-vl:free
      - key: MODEL_REQUESTS_PER_MINUTE
        value: "18"
      - key: UNDERCOVER_API
        value: https://undercover-fde-app.onrender.com
      - key: DATABASE_URL
        sync: false
      - key: OPENROUTER_API_KEY
        sync: false
      - key: UNDERCOVER_API_KEY
        sync: false

  - type: web
    name: undercover-fde-copilot
    runtime: python
    plan: free
    region: singapore
    branch: main
    autoDeployTrigger: "off"
    buildCommand: uv sync --frozen --only-group runtime --only-group context
    startCommand: uv run --no-sync python -m context & uv run --no-sync uvicorn agent.copilot.entrypoint:app --host 0.0.0.0 --port $PORT
    healthCheckPath: /ping
    envVars:
      - key: WEB_CONCURRENCY
        value: "1"
      - key: MODEL_NAME
        value: nvidia/nemotron-3.5-super-vl:free
      - key: MODEL_REQUESTS_PER_MINUTE
        value: "18"
      - key: UNDERCOVER_API
        value: https://undercover-fde-app.onrender.com
      - key: DATABASE_URL
        sync: false
      - key: OPENROUTER_API_KEY
        sync: false
```

Four choices in it differ from the notebooks or matter later:

- **The names** make the addresses, so the services can point at each other from the first deploy. All three were unused on 2026-12-13. If you change a name, change it in the addresses too, with no `/` at the end.
- **`region: singapore`** is Render's closest to your Supabase project, which is in Tokyo. The notebooks suggest Virginia, for a database in us-east-1. A service's region can't be changed later.
- **`MODEL_NAME`** must be on all three. Without it the claim agent, the check and the improver use a paid model.
- **`WEB_CONCURRENCY: "1"`** keeps each service to one process. Render can set this itself, and a second process would double the memory and the database connections.

The app deliberately gets no `OPENROUTER_API_KEY`. That keeps the paid judge off, so evaluations show "Not graded".

Then commit and push it:

```
git add render.yaml
git commit -m "Add the Render Blueprint"
git push origin main
```

The file holds no secrets. `sync: false` makes Render ask you for each one.

## Step 3: Deploy all three

1. In the [Render Dashboard](https://dashboard.render.com), choose **New**, then **Blueprint**.
2. Choose **Connect** beside your `undercover` repository, name the Blueprint and pick the branch `main`.
3. Fill in the secrets Render asks for, copied from your `.env`, without any quotes around them:

   | Key | App | Agent | Copilot |
   |---|---|---|---|
   | `DATABASE_URL` | yes | yes | yes |
   | `VITE_SUPABASE_URL` | yes | | |
   | `VITE_SUPABASE_PUBLISHABLE_KEY` | yes | | |
   | `UNDERCOVER_API_KEY` | yes | yes, the same | never |
   | `OPENROUTER_API_KEY` | never | yes | yes |

   - Use `DATABASE_URL` exactly as in `.env`: the session pooler, on port 5432. Don't use the address made for Lambda, on port 6543.
   - `.env` has two `OPENROUTER_API_KEY` lines. Use the one that isn't commented out.
4. Check that all three services are listed as free, then choose **Deploy Blueprint**.

The first builds take several minutes. The order they finish in doesn't matter.

## Step 4: Check the addresses

Open each service in the dashboard and look at its `onrender.com` address. If all three match `render.yaml`, go on to Step 5.

If Render added a suffix because a name was taken, put the real addresses in `render.yaml` and push:

- in the app: `UNDERCOVER_AGENT` and `UNDERCOVER_COPILOT`
- in the agent and the Copilot: `UNDERCOVER_API`

Render applies the change from the push.

## Step 5: Wake the services

A free service stops after 15 minutes with no incoming request, and takes about a minute to start. The app waits only 10 seconds for an agent, so wake them first.

Run this in a terminal, and leave it running while you work:

```bash
APP=https://undercover-fde-app.onrender.com
AGENT=https://undercover-fde-agent.onrender.com
COPILOT=https://undercover-fde-copilot.onrender.com

health() { curl -s -m 120 -X POST "$1/invocations" -H "Content-Type: application/json" -d '{"operation":"health"}'; }

while true; do
  until curl -s -m 120 "$APP/api/health" | grep -q '"ok"'; do sleep 5; done
  until health "$AGENT" | grep -q '"healthy"'; do sleep 5; done
  until health "$COPILOT" | grep -q '"healthy"'; do sleep 5; done
  echo "$(date +%H:%M) all three are ready"
  sleep 300
done
```

- It also keeps the agent awake during long work. The agent's own calls to the app and the model are outgoing, and Render counts only incoming requests, so a run of over 15 minutes could otherwise be cut off.
- It asks for `health` where the notebooks open `/ping`. `health` also opens the agent's database connection, so it finds a wrong `DATABASE_URL`, which `/ping` doesn't.
- Stop it with Ctrl+C when you finish. The three services share 750 free hours a month, which is about 8 hours a day with all three awake.

## Step 6: Check that it works

Stop `npm run dev` on your laptop first. Supabase's free plan allows 15 connections, and the three services can use 12.

**Don't run `npm run seed`** unless you want to lose your records. It empties the same database that Render uses.

1. **The app.** Open its address and sign in as Dana Whitfield. You see the same claims as before.
2. **The key.** Open `/api/claims/CLM-1901` on the app's address in your browser. It's refused: "Please sign in or send a valid X-API-Key".
3. **The agent.** On the Scoreboard, tick **Only its five tiny claims** and start an evaluation. It makes about 35 model requests. The page should show your free model and a **Model cost** of $0.0000. Don't start a dispatch as a test: it takes every waiting claim.
4. **The Copilot.** In the sidebar, ask "What needs me?", then "Why does CLM-... need me?" about a claim it names. If a payout is waiting, ask it to sign off on that claim and confirm on the card. That really records the payment in your database.
5. **Saved conversations.** On the Copilot's **Deploys** page, choose **Manual Deploy**, then **Restart service**. Wait for the Step 5 script to say ready, reload the dashboard, and carry on from **Earlier conversations**.

OpenRouter allows 50 free requests a day, or 1,000 once you have bought credit.

## Step 7: Remove what's left on AWS

Do this once Step 6 works. Nothing on Render depends on AWS.

Run `labs/week3day5_lab2.ipynb` from the top, including its `agentcore` commands in the terminal. It deletes for good the runtimes, the Gateway, both Memories, the Lambda functions, the credentials and the CDK bootstrap. What the Memories learned about customers and handlers goes with them. Supabase isn't touched.

Finish with its Part 6: each line of the first check should say `none`.

## Deploying a change later

`autoDeployTrigger: "off"` means a push doesn't deploy new code, which saves your 500 free build minutes a month. To deploy, open each service that changed and choose **Manual Deploy**, then **Deploy latest commit**:

| Changed | Deploy |
|---|---|
| `backend/`, `dashboard/`, `data/` | The app |
| `agent/` | The agent and the Copilot |
| `context/` | All three, since the app works out payouts from `context/plans.yaml` |
| `pyproject.toml`, `uv.lock` | All three |

Change plain settings in `render.yaml`. Change secrets on the service's **Environment** page, since Render asks for them only once. After changing a `VITE_` value, choose **Save, rebuild, and deploy**, because the build writes it into the dashboard.

## If something goes wrong

| What you see | Cause and fix |
|---|---|
| "The agent's service is not running", "The Copilot isn't running" or "The agent didn't answer in time" | It was asleep, or an address is wrong. Run the Step 5 script and check Step 4. After "didn't answer in time", reload before trying again, since the work may have started |
| "The agent answered with an error: The agent's key is missing or wrong" | `UNDERCOVER_API_KEY` differs between the app and the agent |
| Step 5 never gets past the agent or the Copilot | Read its **Logs**. Most likely `DATABASE_URL` is wrong or Supabase has paused the project |
| `MaxClientsInSessionMode`, or too many connections | Something else is using Supabase. Stop `npm run dev` |
| Sign-in fails on a page that otherwise loads | A `VITE_` value is wrong. Correct it and rebuild |
| The app's build stops on the Node version | Add `NODE_VERSION` with the value `26` to the app, and deploy again |
| The agent restarts partway through a run, or the logs say out of memory | Start runs with fewer claim agents at once. Each free service has 512 MB |
| "A dispatch is running" or "An evaluation is running" after the agent was cut off | Wait five minutes and start again. The app then counts the old run as stopped |
| "Authentication error" from Langfuse in the logs | Expected. The service has no Langfuse keys, so it runs without tracing |

## To remove it from Render

Disconnect the Blueprint from its **Settings** page first, then delete each service from its own. While the Blueprint is connected, it can create a deleted service again.

## What was checked

On 2026-12-13, on a laptop, from a clean copy of `main`:

- Both build commands work, and all three start commands bring up a service that answers its health check.
- The app refuses a request without a key, the agent refuses work without its key, and the Copilot refuses a wrong sign-in.
- `render.yaml` is valid against Render's published schema.
- Idle memory was about 270 MB for the agent with its context layer, 240 MB for the Copilot with its own, and 110 MB for the app. Memory during a run wasn't measured.

Nothing was deployed to Render, so its build, its speed on a free instance (a tenth of a CPU) and the steps in its dashboard come from the notebooks and Render's documentation: [Blueprints](https://render.com/docs/infrastructure-as-code), [the Blueprint file](https://render.com/docs/blueprint-spec), [free instances](https://render.com/docs/free), [environment variables](https://render.com/docs/configure-environment-variables).
