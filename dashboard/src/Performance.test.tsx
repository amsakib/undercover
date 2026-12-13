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

it("lists the evaluations newest first with every measure", async () => {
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
  for (const shown of [
    "60%",
    "40%",
    "$1,850.00",
    "80%",
    "$0.01",
    "20s",
    "1m 0s",
  ])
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

it("shows an evaluation's claims beside the handlers', with the misses marked", async () => {
  mockApi({ "GET /api/evaluations/8": EVALUATION });
  render(<EvaluationPage runId={8} />);
  expect(
    await screen.findByRole("heading", { name: "Evaluation 8" }),
  ).toBeDefined();
  expect(
    screen.getByText("Why it stopped: The agent stopped answering"),
  ).toBeDefined();
  expect(
    within(screen.getByRole("list", { name: "Measures" })).getByText(
      "$1,850.00",
    ),
  ).toBeDefined();
  const rows = within(
    screen.getByRole("table", { name: "Evaluation claims" }),
  ).getAllByRole("row");
  expect(rows).toHaveLength(4);
  const miss = rows[2];
  expect(miss.className).toBe("miss");
  expect(within(miss).getByText("Miss")).toBeDefined();
  expect(within(miss).getByText("Declined")).toBeDefined();
  expect(within(miss).getByText("$680.00")).toBeDefined();
  expect(within(miss).getByText("$1,500.00")).toBeDefined();
  expect(within(miss).getByText("E8-CLM-1112").getAttribute("href")).toBe(
    "#/claims/E8-CLM-1112",
  );
  expect(rows[1].className).toBe("");
  expect(within(rows[3]).getByText("undecided")).toBeDefined();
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

it("shows the average grade and the judge's cost, or Not graded", async () => {
  const ungraded = { ...OLDER, measures: { ...MEASURES, grade: null } };
  mockApi({ "GET /api/evaluations": [NEWER, ungraded] });
  render(<PerformancePage />);
  const table = within(
    await screen.findByRole("table", { name: "Evaluations" }),
  );
  expect(table.getByText("Average grade")).toBeDefined();
  expect(table.getByText("Judge cost")).toBeDefined();
  expect(table.getByText("1.85 of 3")).toBeDefined();
  expect(table.getByText("Not graded")).toBeDefined();
  expect(table.getAllByText("under $0.01")).toHaveLength(2);
});

it("shows each claim's grade and its two checks as Yes or No", async () => {
  mockApi({ "GET /api/evaluations/8": EVALUATION });
  render(<EvaluationPage runId={8} />);
  const rows = within(
    await screen.findByRole("table", { name: "Evaluation claims" }),
  ).getAllByRole("row");
  const cells = within(rows[1]).getAllByRole("cell");
  expect(cells.at(-3)?.textContent).toBe("A 2.60");
  expect(cells.at(-2)?.textContent).toBe("Yes");
  expect(cells.at(-1)?.textContent).toBe("No");
  expect(rows[2].textContent).toContain("Not graded");
});
