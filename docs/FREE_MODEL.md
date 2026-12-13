# Running UnderCover on a free model

Set one environment variable, `MODEL_NAME`, to a free model on OpenRouter. It replaces every paid model our code chooses except the judge, with no code change. On AWS it has to be set in two places: for the app and for the agent.

| What calls a model | Who reads `MODEL_NAME` | Without it |
|---|---|---|
| The claim agent | The app. It records the model on each run, and the agent uses what the run records | `openai/gpt-6-luna`, paid |
| The check for hidden instructions | The agent | `openai/gpt-6-luna`, paid |
| The improver | The agent | `openai/gpt-6-luna`, paid |
| The Copilot | The Copilot | `openrouter/free`, free |
| The judge that grades evaluations (Jev) | Nobody: `MODEL_NAME` doesn't change it | Paid, whenever the app has `OPENROUTER_API_KEY` |

So the app and the agent must both have it. If only the app has it, the check and the improver are still paid. If only the agent has it, the claim agent is still paid.

## On the laptop

In `.env`, which the app and the agent both read:

```
MODEL_NAME=nvidia/nemotron-3.5-super-vl:free
MODEL_REQUESTS_PER_MINUTE=18
```

- The model must support tool calls and structured outputs. The one above worked 10 claims on 2026-12-12 at $0. `openrouter/free` also works as a name: OpenRouter then picks a free model for each request.
- `MODEL_REQUESTS_PER_MINUTE` keeps the agent under OpenRouter's limit for free models. Five claims take about 35 requests.
- OpenRouter also limits free models by the day: 50 requests, or 1,000 once you have bought credit. The full queue doesn't fit in 50.
- Restart `npm run dev` after changing `.env`. No reseed is needed.

**The judge is still paid on the laptop**, because the app and the agent share one `.env` with the OpenRouter key. To turn it off, add this line. Evaluations then show "Not graded", and accuracy and the other measures still work:

```
JUDGE_URL=http://127.0.0.1:9
```

## On AWS

The app runs on Lambda and the agent on AgentCore Runtime. All the notebook changes are in `labs/week3day4_lab2.ipynb`.

### 1. The app on Lambda

In the cell that defines `app_environment`, add `MODEL_NAME`:

```python
app_environment = {
    "DATABASE_URL": POOLED_DATABASE_URL,
    "VITE_SUPABASE_URL": os.environ["VITE_SUPABASE_URL"],
    "UNDERCOVER_API_KEY": API_KEY,
    "MODEL_NAME": os.environ["MODEL_NAME"],
}
```

The later cell that adds `UNDERCOVER_AGENT_RUNTIME` sends this same dictionary, so `MODEL_NAME` stays set.

The app on Lambda has no `OPENROUTER_API_KEY`, so the judge is never called there.

### 2. The agent on AgentCore Runtime

`agentcore deploy` passes on only the settings named in `SETTINGS` in `agentcore/cdk/lib/cdk-stack.ts`. `MODEL_NAME` and `MODEL_REQUESTS_PER_MINUTE` were added to it on 2026-12-12. In a copy of the project from before that, add them, or they are dropped with no error.

**Give them values.** In the notebook cell that writes `agentcore/.env.local`, add both to `settings`:

```python
settings = {
    "UNDERCOVER_API": app_url,
    "UNDERCOVER_GATEWAY_URL": gateway_url,
    "UNDERCOVER_MEMORY_ID": memory_id,
    "MODEL_NAME": os.environ["MODEL_NAME"],
    "MODEL_REQUESTS_PER_MINUTE": os.environ["MODEL_REQUESTS_PER_MINUTE"],
}
```

**Deploy:** run `agentcore deploy` in the `undercover` folder. If the agent is already deployed, this makes a new version of it, which new work uses.

This covers the model calls only. Lambda, Runtime, the Gateway and the Memory have their own AWS charges.

### On Render instead

The free route in `labs/week3day4_lab2free.ipynb` needs no code change. Add `MODEL_NAME` under **Environment Variables** to both web services, the app's and the agent's, and `MODEL_REQUESTS_PER_MINUTE` to the agent's.

## Checking that it's free

1. On the Performance page, choose **New evaluation** and start one with **Only its five tiny claims** ticked. The box is unticked by default. A dispatch from the Claims page works 5 claims unless you change **Claims to work**; with the box cleared it takes every waiting claim, 26 after a fresh seed.
2. The evaluation's page shows its model, which should be the free one. This confirms the app's setting.
3. Open a claim's details there: its **Model cost** should be $0.00. It includes the check, so this confirms the agent's setting too.
4. OpenRouter's activity page lists every request with its model and cost, the judge's included.

To save the day's requests, **Stop dispatch** on the Claims page ends a run before its next model calls, and **Resume dispatch** works the claims it left, on another day if need be. Five claims take about 35 requests.

On the laptop, `uv run -m agent CLM-1001` works a single claim, with the app and the context layer running. It first carries on with any claims still in progress.

## Changing the model in the code instead

`MODEL_NAME` is the better way: these are the defaults for everyone, several tests expect them, and a change here has to be deployed again. If you do want to change the defaults:

| What | Where | Change |
|---|---|---|
| The claim agent, in version 1 | `backend/seed.py` | `FIRST_MODEL`, and `FIRST_EFFORT = "default"`. Then run `npm run seed`, which empties the database |
| The check | `agent/check.py` | `CHECK_MODEL`, and `CHECK_EFFORT = "default"` |
| The improver | `agent/improver.py` | `MODEL`, and `EFFORT = "default"` |
| The models the improver may propose | `data/models.json` | Add the free model with `"reasoning_efforts": ["default"]` and both prices `0`, and remove the paid ones |

`default` means that no reasoning effort is sent, which many free models don't accept.

`MODEL_NAME` is read in `backend/business_settings.py` (`model_used` and `models_allowed`) and `agent/connections.py` (`own_model`).

## What was checked

- On the laptop, the free model was checked live on 2026-12-12 (`docs/STATUS.md`).
- The change to `SETTINGS` was checked by building the CloudFormation template from a copy of the project. Without it, neither setting is in the runtime's environment variables; with it, both are.
- Nothing was deployed to AWS.
