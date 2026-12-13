# Process

`uv sync` and `npm install` at the repo root install everything, including a git pre-commit hook. `npm run dev` starts the backend, the agent (its AgentCore app on port 8080, restarted when its code changes; stop `agentcore dev`, which uses the same port, first), the Copilot (its AgentCore app on port 8081, restarted in the same way), the context layer (`uv run -m context`, an MCP server at `http://127.0.0.1:8006/mcp`) and the dashboard, passing them `.env`. `npm run seed` reseeds the database; stop `npm run dev` and any agent run first.

`npm run build` builds the dashboard into `dashboard/dist`, which the backend then serves at `/`, as it does on AWS Lambda (`docs/TECH_STACK.md`).

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- TypeScript: ESLint, Prettier, tsc, and vitest with 80% coverage
- Playwright end-to-end tests

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Planning

When asked to plan, as in "Please plan the pilot", write the plan to `docs/PLAN.md` and write no code.

- Start with the design: the modules you will add or change and what each one owns, checked against `docs/CODE_STANDARDS.md`. If the existing code does not fit the standards, the first phase restructures it before anything is built on top.
- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages you check in the browser with the Playwright MCP server. Write each one as a checkbox.
- End each phase's criteria with "The phase's diff passes a review against `docs/CODE_STANDARDS.md`".
- Then stop and wait until you are asked to implement the plan.

## Implementing

When asked to implement the plan, as in "Please implement the plan for the pilot", build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Review the phase's diff as a reviewer would before you commit it: read it against every point in `docs/CODE_STANDARDS.md`, look for duplication, hard-coded values, a second way of doing something already done, modules reaching into each other and hand-written versions of what the framework provides, and fix what you find. Green checks are necessary but not enough: they test behavior, not design.
4. Tick off its criteria in `docs/PLAN.md` and update `docs/STATUS.md`.
5. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, run `npm run check`, review the whole change once more against `docs/CODE_STANDARDS.md`, and report the results.

## Rules

- Add tests with each change. Tests never call a model; use a stub model.
- When you extend existing code, fit it to the standards first. Never pile a new feature onto a module that already does too much.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Never push.
- Don't open `data/evals/` unless you're asked to.
- Live checks with a real model use the runs a brief names, such as a dispatch from the dashboard, evaluations on the scoreboard and rounds of improvement on the Improvement page, after one `npm run seed`, rather than capped or open-ended runs. A round is a live run like the others: it spends up to its spending limit. Free models share one rate limit (`MODEL_REQUESTS_PER_MINUTE`) and a daily request cap, so keep to those runs; a round needs more requests than a free model allows in a day, so on a free model rounds are checked by their tests, not live.
- Tests never call the judge, Supabase Auth, AWS or the Gateway: the judge's one call is stubbed, tokens are signed with a test key, and memory is a stand-in store. The end-to-end tests talk to a stand-in for the Copilot (`e2e/copilot.py`). `npm run check` reads no `.env`.
- The dashboard needs a signed-in handler. For browser checks on the live app, the handler's password (`HANDLER_PASSWORD` in `.env`) belongs to the hosted Supabase project, so the person signs in by hand; a coding agent signs in only to the end-to-end stand-ins on localhost, with the test password in `e2e/helpers.ts`.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.
