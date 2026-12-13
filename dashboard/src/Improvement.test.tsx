import {
  act,
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Configuration, Measures, Recipe, Round, RoundStage } from "./api";
import { ImprovementPage } from "./ImprovementPage";
import { DANA, MARCUS, mockApi, renderAs } from "./testApi";

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn(function (
    this: HTMLDialogElement,
  ) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.open = false;
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const MEASURES: Measures = {
  decision_accuracy: 0.7,
  accuracy: 0.64,
  cost_of_mistakes: 300,
  straight_through: 0.5,
  grade: 1.8,
  cost_per_claim: 0.004,
  judge_cost: 0.01,
  seconds_per_claim: 12,
  run_seconds: 60,
};

const SETTINGS = {
  approval_limit: 1000,
  objectives: { accuracy: 0.6, grade: 1 },
  noise: {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 0.15,
    seconds_per_claim: 0.15,
  },
  tolerance: {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 1,
    seconds_per_claim: 0.25,
  },
  spending_limit: 0.5,
  agents_at_once: 25,
};

function round(changes: Partial<Round> = {}): Round {
  return {
    round_id: 1,
    recipe_version: 1,
    settings: SETTINGS,
    stage: "first_evaluations",
    progress: 1,
    version_tried: null,
    reason: null,
    before: null,
    after: null,
    verdict: null,
    why: null,
    proposal: null,
    started_by: "HND-01",
    started_by_name: "Dana Whitfield",
    started_at: "2026-12-05T10:00:00+00:00",
    finished_at: null,
    stop_reason: null,
    decisions: [],
    cost: 0.1234,
    evaluation_sets: ["evaluation", "held_out", "held_out"],
    ...changes,
  };
}

const CHANGE = round({
  stage: "awaiting_change",
  proposal: {
    kind: "change",
    instructions: "New instructions",
    model: "openai/gpt-6-luna",
    reasoning_effort: "medium",
    reason: "Spell out the waiting periods.",
    before: { model: "openai/gpt-6-luna", reasoning_effort: "low" },
    diff: [
      { kind: "same", text: "## Your goal" },
      { kind: "added", text: "Check every receipt." },
      { kind: "removed", text: "Be quick." },
    ],
  },
});

function versionRow(
  version: number,
  status: Configuration["versions"][number]["status"],
  accuracy: number,
) {
  return {
    version,
    instructions: "Instructions",
    model: "openai/gpt-6-luna",
    reasoning_effort: "low",
    reason: version === 1 ? "The first version" : "A change",
    proposed_by: version === 1 ? "UnderCover" : "UnderCover Improver",
    approved_by: version === 1 ? null : "HND-01",
    approved_by_name: version === 1 ? null : "Dana Whitfield",
    approved_at: version === 1 ? null : "2026-12-05T10:30:00+00:00",
    created_at: "2026-12-05T10:30:00+00:00",
    round_id: version === 1 ? null : 1,
    status,
    scores: {
      evaluation: { runs: 1, measures: { ...MEASURES, accuracy } },
      held_out: { runs: 2, measures: { ...MEASURES, accuracy } },
    },
  };
}

const CONFIGURATION: Configuration = {
  current: 2,
  versions: [
    versionRow(3, "rolled_back", 0.6),
    versionRow(2, "current", 0.76),
    versionRow(1, "kept", 0.64),
  ],
};

const RECIPES: Recipe[] = [
  {
    version: 2,
    text: "## Recipe 2",
    reason: "Smaller steps.",
    proposed_by: "UnderCover Improver",
    approved_by: "HND-01",
    approved_by_name: "Dana Whitfield",
    approved_at: "2026-12-05T11:00:00+00:00",
    created_at: "2026-12-05T11:00:00+00:00",
    round_id: 1,
  },
  {
    version: 1,
    text: "## Recipe 1",
    reason: "The team's recipe from the lab",
    proposed_by: "UnderCover",
    approved_by: null,
    approved_by_name: null,
    approved_at: null,
    created_at: "2026-12-05T09:00:00+00:00",
    round_id: null,
  },
];

function routes(rounds: Round[], extra: Record<string, unknown> = {}) {
  return mockApi({
    "GET /api/rounds": rounds,
    "GET /api/configuration": CONFIGURATION,
    "GET /api/recipes": RECIPES,
    ...extra,
  });
}

const STAGES: [RoundStage, number, string][] = [
  ["first_evaluations", 2, "EvaluateEvaluation 2 of 3"],
  ["improver_working", 0, "ProposeThe improver is working"],
  ["awaiting_change", 0, "Your approvalWaiting for a handler"],
  ["evaluating", 3, "VerdictEvaluation 3 of 3"],
  ["verdict", 0, "VerdictWorking it out"],
];

async function steps() {
  const stepper = await screen.findByRole("list", {
    name: "Where the round has got to",
  });
  return within(stepper).getAllByRole("listitem");
}

it.each(STAGES)("shows the %s stage", async (stage, progress, text) => {
  routes([round({ stage, progress })]);
  renderAs(DANA, <ImprovementPage />);
  const found = await steps();
  expect(found).toHaveLength(4);
  const here = found.filter((li) => li.getAttribute("aria-current") === "step");
  expect(here.map((li) => li.textContent)).toEqual([text]);
});

const RECIPE_ROUND = {
  version_tried: 2,
  verdict: "kept",
  why: "accuracy improved",
} as const;

it("shows a recipe after the four steps, under its own heading", async () => {
  routes([
    round({
      ...RECIPE_ROUND,
      stage: "awaiting_recipe",
      proposal: {
        kind: "recipe",
        recipe: "## Recipe 3",
        reason: "Look at the misses first.",
        diff: [{ kind: "added", text: "Look at the misses first." }],
      },
    }),
  ]);
  renderAs(DANA, <ImprovementPage />);
  for (const step of await steps()) expect(step.className).toBe("step-done");
  expect(
    screen.getByText(/^Version 2: kept\. accuracy improved/),
  ).toBeDefined();
  expect(
    screen.getByRole("heading", { name: "The improver proposes a new recipe" }),
  ).toBeDefined();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDefined();
});

it("says when the improver works on its recipe", async () => {
  routes([round({ ...RECIPE_ROUND, stage: "improver_working" })]);
  renderAs(DANA, <ImprovementPage />);
  for (const step of await steps()) expect(step.className).toBe("step-done");
  expect(screen.getByText(/now looking at its own recipe/)).toBeDefined();
});

it("keeps its layout as it polls", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = routes([round({ stage: "evaluating", progress: 1 })]);
  renderAs(DANA, <ImprovementPage />);
  await screen.findByText("Evaluation 1 of 3");
  const panel = screen.getByRole("region", { name: "The open round" });
  routes([round({ stage: "evaluating", progress: 2 })]);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(2100);
  });
  expect(await screen.findByText("Evaluation 2 of 3")).toBeDefined();
  expect(screen.getByRole("region", { name: "The open round" })).toBe(panel);
  expect(screen.queryByText("Loading the rounds.")).toBeNull();
  expect(fetchMock).toHaveBeenCalled();
});

it("shows a change waiting for approval with its diff", async () => {
  routes([CHANGE]);
  renderAs(DANA, <ImprovementPage />);
  expect(
    await screen.findByText("Spell out the waiting periods."),
  ).toBeDefined();
  expect(
    screen.getByText("Model", { selector: "dt" }).nextSibling?.textContent,
  ).toBe("gpt-6-luna at low → gpt-6-luna at medium");
  const diff = screen.getByRole("list", {
    name: "Changes to the instructions",
  });
  expect(
    within(diff).getByLabelText("Added: Check every receipt."),
  ).toBeDefined();
  expect(within(diff).getByLabelText("Removed: Be quick.")).toBeDefined();
});

it("asks before it approves", async () => {
  const fetchMock = routes([CHANGE], {
    "POST /api/rounds/1/approve": { status: "accepted" },
  });
  renderAs(DANA, <ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  const dialog = screen.getByRole("dialog", { name: "Approve this version?" });
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(
    false,
  );
  fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
  await vi.waitFor(() => {
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          url === "/api/rounds/1/approve" && init?.method === "POST",
      ),
    ).toBe(true);
  });
});

it("asks before it rejects, and needs a reason", async () => {
  const fetchMock = routes([CHANGE], {
    "POST /api/rounds/1/reject": { status: "accepted" },
  });
  renderAs(DANA, <ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
  const dialog = screen.getByRole("dialog", { name: "Reject this version?" });
  const confirm = within(dialog).getByRole("button", { name: "Reject" });
  expect(confirm).toHaveProperty("disabled", true);
  fireEvent.change(within(dialog).getByLabelText("Reason"), {
    target: { value: "Too long for the handlers" },
  });
  fireEvent.click(confirm);
  await vi.waitFor(() => {
    const post = fetchMock.mock.calls.find(
      ([url]) => url === "/api/rounds/1/reject",
    );
    expect(JSON.parse(post?.[1]?.body as string)).toEqual({
      reason: "Too long for the handlers",
    });
  });
});

it("says why when the service refuses an approval", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      if (init?.method === "POST")
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "A dispatch is running" }), {
            status: 409,
          }),
        );
      const found: Record<string, unknown> = {
        "/api/rounds": [CHANGE],
        "/api/configuration": CONFIGURATION,
        "/api/recipes": RECIPES,
      };
      return Promise.resolve(new Response(JSON.stringify(found[input])));
    }),
  );
  renderAs(DANA, <ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  fireEvent.click(
    within(
      screen.getByRole("dialog", { name: "Approve this version?" }),
    ).getByRole("button", { name: "Approve" }),
  );
  expect((await screen.findByRole("alert")).textContent).toBe(
    "A dispatch is running",
  );
});

it("disables every action for Marcus, and says why", async () => {
  routes([CHANGE]);
  renderAs(MARCUS, <ImprovementPage />);
  for (const name of ["Approve", "Reject", "Stop round"])
    expect(await screen.findByRole("button", { name })).toHaveProperty(
      "disabled",
      true,
    );
  expect(
    screen.getAllByText(/sign off payouts over the limit can do this/).length,
  ).toBeGreaterThan(0);

  cleanup();
  routes([]);
  renderAs(MARCUS, <ImprovementPage />);
  expect(
    await screen.findByRole("button", { name: "Start a round" }),
  ).toHaveProperty("disabled", true);
});

it("asks before it starts or stops a round", async () => {
  const fetchMock = routes([], {
    "POST /api/rounds/start": { status: "accepted" },
  });
  renderAs(DANA, <ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Start a round" }));
  const dialog = screen.getByRole("dialog", { name: "Start a round?" });
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Start a round" }),
  );
  await vi.waitFor(() => {
    expect(
      fetchMock.mock.calls.some(([url]) => url === "/api/rounds/start"),
    ).toBe(true);
  });

  cleanup();
  const stopping = routes([round({ stage: "improver_working" })], {
    "POST /api/rounds/1/stop": round({ stage: "stopped" }),
  });
  renderAs(DANA, <ImprovementPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Stop round" }));
  fireEvent.click(
    within(screen.getByRole("dialog", { name: "Stop round 1?" })).getByRole(
      "button",
      { name: "Stop round" },
    ),
  );
  await vi.waitFor(() => {
    expect(
      stopping.mock.calls.some(([url]) => url === "/api/rounds/1/stop"),
    ).toBe(true);
  });
});

it("says why a round stopped", async () => {
  routes([
    round({ round_id: 2, stage: "finished" }),
    round({ stage: "stopped", stop_reason: "Stopped by Dana Whitfield" }),
  ]);
  renderAs(DANA, <ImprovementPage />);
  const why = await screen.findAllByText("Why it stopped");
  expect(why).toHaveLength(1);
  expect(why[0].nextSibling?.textContent).toBe("Stopped by Dana Whitfield");
});

it("lists the rounds newest first with what each found", async () => {
  const kept = round({
    round_id: 2,
    stage: "finished",
    version_tried: 2,
    reason: "Spell out the waiting periods.",
    before: MEASURES,
    after: { ...MEASURES, accuracy: 0.76, grade: 2.1 },
    verdict: "kept",
    why: "accuracy improved",
    cost: 0.3456,
    decisions: [
      {
        decision_id: 2,
        kind: "change",
        decision: "approved",
        reason: "",
        decided_by: "HND-01",
        decided_by_name: "Dana Whitfield",
        decided_at: "2026-12-05T10:30:00+00:00",
      },
    ],
  });
  const rejected = round({
    round_id: 1,
    stage: "finished",
    decisions: [
      {
        decision_id: 1,
        kind: "change",
        decision: "rejected",
        reason: "Too long",
        decided_by: "HND-01",
        decided_by_name: "Dana Whitfield",
        decided_at: "2026-12-05T10:10:00+00:00",
      },
    ],
  });
  routes([kept, rejected]);
  renderAs(DANA, <ImprovementPage />);
  const list = await screen.findByRole("list", { name: "Rounds" });
  const items = within(list)
    .getAllByRole("listitem")
    .filter((li) => li.classList.contains("round"));
  expect(items[0].textContent).toContain("Round 2");
  expect(items[0].textContent).toContain("Kept");
  expect(items[0].textContent).toContain("64% → 76%");
  expect(items[0].textContent).toContain("1.80 of 3 → 2.10 of 3");
  expect(items[0].textContent).toContain("Kept: accuracy improved");
  expect(items[0].textContent).toContain("Approved the change, Dana Whitfield");
  expect(items[0].textContent).toContain("$0.35");
  expect(items[1].textContent).toContain("Rejected the change, Dana Whitfield");
  expect(items[1].textContent).toContain("Too long");
  expect(items[1].textContent).toContain("Nothing tried");
});

it("charts the accuracy and the grade of each version, each on its own axis", async () => {
  routes([]);
  renderAs(DANA, <ImprovementPage />);
  const chart = (name: RegExp) => screen.findByRole("img", { name });
  const accuracy = await chart(/^Accuracy of each version/);
  const grades = await chart(/^Explanation grade of each version/);
  for (const each of [accuracy, grades]) {
    expect(each.querySelectorAll(".dot")).toHaveLength(3);
    // Versions 1 and 2 were kept, and 3 was rolled back
    expect(each.querySelectorAll(".chart-line")).toHaveLength(1);
    expect(each.querySelectorAll(".status-rolled_back .dot")).toHaveLength(1);
  }
  expect(accuracy.textContent).toContain("Version 2, current: 76%");
  expect(accuracy.textContent).toContain("v2 current");
  expect(grades.textContent).toContain("Version 3, rolled back: 1.80 of 3");
  const key = accuracy.closest("figure")?.querySelector("figcaption");
  expect(key?.textContent.trim()).toBe("Kept Rolled back");
  const rows = within(
    screen.getByRole("table", { name: "Versions on the charts" }),
  ).getAllByRole("row");
  expect(rows[3].textContent).toBe("Version 3Rolled back60%1.80 of 3");
});

it("charts a version being tried off the line", async () => {
  routes([], {
    "GET /api/configuration": {
      current: 1,
      versions: [versionRow(2, "tried", 0.7), versionRow(1, "current", 0.64)],
    },
  });
  renderAs(DANA, <ImprovementPage />);
  const accuracy = await screen.findByRole("img", { name: /^Accuracy/ });
  expect(accuracy.querySelectorAll(".chart-line")).toHaveLength(0);
  expect(accuracy.querySelectorAll(".status-tried .dot")).toHaveLength(1);
});

it("opens a recipe version to its diff", async () => {
  routes([], {
    "GET /api/recipes/2": {
      ...RECIPES[0],
      diff: [
        { kind: "removed", text: "## Recipe 1" },
        { kind: "added", text: "## Recipe 2" },
      ],
    },
  });
  renderAs(DANA, <ImprovementPage />);
  const table = await screen.findByRole("table", { name: "Recipe versions" });
  fireEvent.click(
    within(table).getAllByRole("button", { name: "Show changes" })[0],
  );
  const diff = await screen.findByRole("list", {
    name: "Changes in recipe version 2",
  });
  expect(within(diff).getByLabelText("Added: ## Recipe 2")).toBeDefined();
});

it("says how to start when there are no rounds yet", async () => {
  routes([]);
  renderAs(DANA, <ImprovementPage />);
  expect(await screen.findByText(/No rounds yet. Start a round/)).toBeDefined();
});

it("says what to do when the page doesn't load", async () => {
  mockApi({});
  renderAs(DANA, <ImprovementPage />);
  expect(
    await screen.findByText(/Check that the backend is running/),
  ).toBeDefined();
});
