import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Evaluation, EvaluationRun } from "./api";
import { ClaimPage } from "./ClaimPage";
import { EvaluationPage } from "./EvaluationPage";
import { PerformancePage } from "./PerformancePage";
import { CLAIM, mockApi, playDialogs, POLICY, RUN } from "./testApi";

beforeEach(playDialogs);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const MEASURES = {
  decision_accuracy: 0.6,
  accuracy: 0.4,
  cost_of_mistakes: 1850,
  straight_through: 0.8,
  grade: 1.85,
  cost_per_claim: 0.012,
  judge_cost: 0.002,
  seconds_per_claim: 20,
  run_seconds: 60,
};

const NEWER: EvaluationRun = {
  run_id: 8,
  model: RUN.model,
  reasoning_effort: RUN.reasoning_effort,
  started_at: RUN.started_at,
  finished_at: null,
  stop_reason: "The agent stopped answering",
  cost: RUN.cost,
  seconds: RUN.seconds,
  summary: RUN.summary,
  status: "stopped",
  eval_set: "held_out",
  tiny: true,
  concurrency: 5,
  measures: MEASURES,
};

const OLDER: EvaluationRun = {
  ...NEWER,
  run_id: 7,
  status: "finished",
  eval_set: "evaluation",
  tiny: false,
  concurrency: 25,
  measures: { ...MEASURES, accuracy: 1 },
};

it("lists the evaluations newest first with their measures", async () => {
  mockApi({ "GET /api/evaluations": [NEWER, OLDER] });
  render(<PerformancePage />);
  const table = within(
    await screen.findByRole("table", { name: "Evaluations" }),
  );
  const rows = table.getAllByRole("row");
  expect(rows).toHaveLength(3);
  const newer = within(rows[1]);
  expect(newer.getByText("Evaluation 8").getAttribute("href")).toBe(
    "#/performance/8",
  );
  expect(newer.getByText("Held-out set (tiny)")).toBeDefined();
  expect(newer.getByText("Stopped")).toBeDefined();
  for (const shown of ["40%", "$1,850.00", "80%", "$0.01", "20s"])
    expect(newer.getByText(shown)).toBeDefined();
  const older = within(rows[2]);
  expect(older.getByText("Evaluation set")).toBeDefined();
  expect(older.getByText("100%")).toBeDefined();
  expect(older.getByText("Finished")).toBeDefined();
});

it("says when no evaluation has run", async () => {
  mockApi({ "GET /api/evaluations": [] });
  render(<PerformancePage />);
  expect(await screen.findByText("No evaluation has run yet.")).toBeDefined();
});

it("starts an evaluation with the set, tiny and N", async () => {
  const fetchMock = mockApi({
    "GET /api/evaluations": [],
    "POST /api/evaluations/start": { status: "accepted" },
  });
  render(<PerformancePage />);
  fireEvent.click(screen.getByRole("button", { name: "New evaluation" }));
  const form = within(
    screen.getByRole("dialog", { name: "Start an evaluation" }),
  );
  const agents = form.getByRole("spinbutton", { name: /Claim agents at once/ });
  await vi.waitFor(() => {
    expect((agents as HTMLInputElement).value).toBe("3");
  });
  fireEvent.change(form.getByRole("combobox", { name: "Set" }), {
    target: { value: "held_out" },
  });
  fireEvent.click(form.getByRole("checkbox", { name: /five tiny claims/ }));
  fireEvent.change(agents, { target: { value: "5" } });
  fireEvent.click(form.getByRole("button", { name: "Start evaluation" }));
  await vi.waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  const start = fetchMock.mock.calls.find(
    ([path]) => path === "/api/evaluations/start",
  );
  expect(start?.[1]?.body).toBe(
    JSON.stringify({ concurrency: 5, eval_set: "held_out", tiny: true }),
  );
});

const SCORED_CLAIM = {
  ...RUN.claims[0],
  claim_id: "E8-CLM-1104",
  copy_of: "CLM-1104",
  agent: { decision: "approve" as const, payout: 420 },
  handler: {
    decision: "approve" as const,
    payout: 420,
    reason: "Covered.",
    reference: "Section 3",
  },
  right: true,
  mistake_cost: 0,
  grade: {
    score: 2.6,
    letter: "A" as const,
    same_grounds: 0.9,
    same_section: 0.2,
    cost: 0.0004,
  },
};

const EVALUATION: Evaluation = {
  ...NEWER,
  claims: [
    SCORED_CLAIM,
    {
      ...SCORED_CLAIM,
      claim_id: "E8-CLM-1112",
      copy_of: "CLM-1112",
      decision: {
        decision: "decline",
        payout: 0,
        reason: "Not covered.",
        section: "Section 9",
      },
      agent: { decision: "decline", payout: 0 },
      handler: {
        decision: "approve",
        payout: 680,
        reason: "Covered.",
        reference: "Section 3",
      },
      grade: null,
      right: false,
      mistake_cost: 1500,
    },
    {
      ...SCORED_CLAIM,
      claim_id: "E8-CLM-1110",
      copy_of: "CLM-1110",
      decision: null,
      agent: { decision: "refer", payout: 0 },
      handler: {
        decision: "refer",
        payout: 0,
        reason: "Unclear.",
        reference: "Section 2",
      },
    },
  ],
};

async function scoredRows() {
  const table = await screen.findByRole("table", { name: "Evaluation claims" });
  return within(table).getAllByRole("row");
}

it("opens an evaluation on its misses, beside the handlers' answers", async () => {
  mockApi({ "GET /api/evaluations/8": EVALUATION });
  render(<EvaluationPage runId={8} />);
  expect(
    await screen.findByRole("heading", { name: "Evaluation 8" }),
  ).toBeDefined();
  expect(
    screen.getByText("Why it stopped: The agent stopped answering"),
  ).toBeDefined();
  const misses = await scoredRows();
  expect(misses).toHaveLength(2);
  const miss = misses[1];
  expect(miss.className).toBe("miss");
  expect(within(miss).getByText("Miss")).toBeDefined();
  expect(within(miss).getByText("Declined")).toBeDefined();
  expect(within(miss).getByText("$680.00")).toBeDefined();
  expect(within(miss).getByText("$1,500.00")).toBeDefined();
  expect(within(miss).getByText("E8-CLM-1112").getAttribute("href")).toBe(
    "#/claims/E8-CLM-1112",
  );
  fireEvent.click(screen.getByRole("button", { name: "All claims 3" }));
  const all = await scoredRows();
  expect(all).toHaveLength(4);
  expect(all[1].className).toBe("");
  expect(within(all[3]).getByText("undecided")).toBeDefined();
});

it("opens an evaluation with no misses on all its claims", async () => {
  mockApi({
    "GET /api/evaluations/8": { ...EVALUATION, claims: [SCORED_CLAIM] },
  });
  render(<EvaluationPage runId={8} />);
  expect(await scoredRows()).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Misses 0" }));
  expect(screen.getByText("The agent got every claim right.")).toBeDefined();
});

it("shows every measure on the evaluation's page", async () => {
  mockApi({ "GET /api/evaluations/8": EVALUATION });
  render(<EvaluationPage runId={8} />);
  const scores = await screen.findByRole("region", { name: "Scores" });
  expect(
    within(scores)
      .getAllByRole("listitem")
      .map((li) => li.textContent),
  ).toEqual([
    "Accuracy40%",
    "Straight through80%",
    "Cost of mistakes$1,850.00",
    "Explanation grade1.85 of 3",
    "Model cost per claim$0.01",
    "Decision accuracy 60%",
    "Time per claim 20s",
    "Run time 1m 0s",
    "Judge cost under $0.01",
  ]);
  expect(screen.getByText(/5 at once/)).toBeDefined();
});

it("says when there is no such evaluation", async () => {
  mockApi({});
  render(<EvaluationPage runId={99} />);
  expect(await screen.findByText("There is no evaluation 99.")).toBeDefined();
});

it("shows no sign-off form on an evaluation's copy", async () => {
  const copy = {
    ...CLAIM,
    claim_id: "E8-CLM-1104",
    status: "awaiting_signoff" as const,
    evaluation_id: 8,
    decision: {
      decision: "approve" as const,
      payout: 1250,
      reason: "Covered.",
      section: "Section 5",
      decided_at: "2026-12-01T10:00:00+00:00",
      calculation: [],
      decided_by: "UnderCover Agent, version 1",
      manual_version: "2026.2",
      signed_off_by: null,
      signed_off_at: null,
      hold_reason: null,
    },
  };
  mockApi({
    "GET /api/claims/E8-CLM-1104": copy,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/E8-CLM-1104/steps": [],
    "GET /api/handlers": [],
  });
  render(<ClaimPage claimId="E8-CLM-1104" />);
  expect(
    await screen.findByText(/Nobody signs off an evaluation/),
  ).toBeDefined();
  expect(
    screen.getByRole("link", { name: "evaluation 8" }).getAttribute("href"),
  ).toBe("#/performance/8");
  expect(screen.queryByRole("button", { name: /Sign off/ })).toBeNull();
});

it("shows the grade, or Not graded", async () => {
  const ungraded = { ...OLDER, measures: { ...MEASURES, grade: null } };
  mockApi({ "GET /api/evaluations": [NEWER, ungraded] });
  render(<PerformancePage />);
  const table = within(
    await screen.findByRole("table", { name: "Evaluations" }),
  );
  expect(table.getByText("1.85 of 3")).toBeDefined();
  expect(table.getByText("Not graded")).toBeDefined();
});

it("compares the latest finished evaluation with the one before it", async () => {
  const latest: EvaluationRun = {
    ...OLDER,
    run_id: 9,
    measures: {
      ...MEASURES,
      accuracy: 0.48,
      cost_of_mistakes: 1400,
      straight_through: 0.7,
    },
  };
  mockApi({
    "GET /api/evaluations": [
      { ...NEWER, run_id: 10 },
      latest,
      { ...OLDER, run_id: 8, tiny: true },
      { ...OLDER, measures: MEASURES },
    ],
  });
  render(<PerformancePage />);
  const panel = await screen.findByRole("region", {
    name: "Latest evaluation",
  });
  expect(panel.textContent).toContain(
    "Evaluation set, compared with evaluation 7",
  );
  const items = within(panel)
    .getAllByRole("listitem")
    .map((li) => li.textContent);
  expect(items).toEqual([
    "Accuracy48%+8 points, better",
    "Straight through70%−10 points, worse",
    "Cost of mistakes$1,400.00−$450.00, better",
    "Explanation grade1.85 of 3No change",
    "Model cost per claim$0.01No change",
  ]);
});

it("compares the first evaluation of a set and size with nothing", async () => {
  mockApi({ "GET /api/evaluations": [NEWER, OLDER] });
  render(<PerformancePage />);
  const panel = await screen.findByRole("region", {
    name: "Latest evaluation",
  });
  expect(panel.textContent).toContain("the first to finish on these claims");
  expect(panel.querySelectorAll(".measure-change")).toHaveLength(0);
});

it("opens a claim to its reasons, grade, time and cost", async () => {
  mockApi({ "GET /api/evaluations/8": EVALUATION });
  render(<EvaluationPage runId={8} />);
  await scoredRows();
  fireEvent.click(screen.getByRole("button", { name: "All claims 3" }));
  for (const id of ["E8-CLM-1104", "E8-CLM-1112"])
    fireEvent.click(screen.getByRole("button", { name: `Details of ${id}` }));
  const rows = await scoredRows();
  expect(rows).toHaveLength(6);
  const facts = (row: HTMLElement) =>
    [...row.querySelectorAll("dd")].map((dd) => dd.textContent);
  expect(facts(rows[2])).toEqual([
    "Covered.",
    "Covered.",
    "A 2.60",
    "Yes",
    "No",
    "40s",
    "$0.01",
  ]);
  expect(facts(rows[4])).toEqual([
    "Not covered.",
    "Covered.",
    "Not graded",
    "40s",
    "$0.01",
  ]);
  fireEvent.click(
    screen.getByRole("button", { name: "Details of E8-CLM-1104" }),
  );
  expect(await scoredRows()).toHaveLength(5);
});
