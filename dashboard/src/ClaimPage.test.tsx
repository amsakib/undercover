import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim, Step } from "./api";
import { ClaimPage } from "./ClaimPage";
import { CLAIM, heldBack, mockApi, POLICY } from "./testApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function routes(claim: Claim, steps: Step[] = []) {
  return {
    "GET /api/claims/CLM-1001": claim,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": steps,
  };
}

it("shows a claim before the agent decides it", async () => {
  mockApi(routes(CLAIM));
  render(<ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText("My flight home from Rome was canceled."),
  ).toBeDefined();
  expect(
    screen.getByText("The agent has not decided this claim yet."),
  ).toBeDefined();
  expect(screen.getByText("Hotel receipt")).toBeDefined();
  expect(screen.getByText("Total claimed")).toBeDefined();
  expect(await screen.findByText("Premium")).toBeDefined();
  expect(screen.getByText("Maya Patel")).toBeDefined();
});

it("is titled with the claim's summary, and whose it is under it", async () => {
  mockApi({
    ...routes(CLAIM),
    "GET /api/customers/CUS-3001": {
      customer_id: "CUS-3001",
      name: "Maya Patel",
    },
    "GET /api/claims/CLM-1001/work": {
      working_since: null,
      seconds: 75,
      cost: 0.02,
    },
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByRole("heading", {
      level: 1,
      name: "Flight home canceled",
    }),
  ).toBeDefined();
  expect(
    await screen.findByText(
      (_, element) =>
        element?.textContent ===
        "Maya Patel · CLM-1001 · $420.00 claimed · Incident Jun 18, 2026 · Submitted Jun 24, 2026",
    ),
  ).toBeDefined();
  const timeline = await screen.findByRole("region", { name: "Timeline" });
  await within(timeline).findByText(/1m 15s/);
  expect(timeline.textContent).toContain("1m 15s · $0.02");
});

it("shows the decision, its reasons and the payment", async () => {
  mockApi(
    routes({
      ...CLAIM,
      status: "decided",
      decision: {
        decision: "approve",
        payout: 1250,
        reason: "The delay is covered.",
        section: "Section 3. Trip Delay",
        decided_at: "2026-11-26T10:00:00+00:00",
        calculation: [],
        decided_by: "UnderCover Agent, version 1",
        manual_version: "2026.2",
        signed_off_by: "HND-01",
        signed_off_at: "2026-11-26T12:05:00+00:00",
        hold_reason: null,
      },
      payment: {
        amount: 1250,
        paid_by: "UnderCover Agent",
        paid_at: "2026-11-26T12:06:00+00:00",
        signed_off_by: "HND-01",
        signed_off_at: "2026-11-26T12:05:00+00:00",
      },
    }),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  const panel = within(await screen.findByRole("region", { name: "Decision" }));
  expect(panel.getByText("Approved")).toBeDefined();
  expect(panel.getByText("$1,250.00")).toBeDefined();
  expect(screen.getByText("The delay is covered.")).toBeDefined();
  expect(screen.getByText("Relied on: Section 3. Trip Delay")).toBeDefined();
  expect(
    screen.getByText(/^Signed off by HND-01 on Nov 26, 2026, \d+:05/),
  ).toBeDefined();
  expect(
    screen.getByText(/^Paid \$1,250\.00 by UnderCover Agent on Nov 26, 2026/),
  ).toBeDefined();
});

it("shows an approved claim that is not paid yet", async () => {
  mockApi(
    routes({
      ...CLAIM,
      status: "decided",
      decision: {
        decision: "approve",
        payout: 420,
        reason: "Covered.",
        section: "Section 3. Trip Delay",
        decided_at: "2026-11-26T10:00:00+00:00",
        calculation: [],
        decided_by: "UnderCover Agent, version 1",
        manual_version: "2026.2",
        signed_off_by: null,
        signed_off_at: null,
        hold_reason: null,
      },
    }),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Not paid yet")).toBeDefined();
});

it("says the agent hasn't worked on a claim only once its steps have loaded", async () => {
  const steps = heldBack<Step[]>();
  mockApi({
    ...routes(CLAIM),
    "GET /api/claims/CLM-1001/steps": steps.promise,
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Hotel receipt")).toBeDefined();
  expect(await screen.findByText("Loading the timeline")).toBeDefined();
  expect(screen.queryByText(/has not worked on this claim/)).toBeNull();
  steps.resolve([]);
  expect(await screen.findByText(/has not worked on this claim/)).toBeDefined();
  expect(screen.queryByText("Loading the timeline")).toBeNull();
});

it("says when the policy and the timeline can't be loaded", async () => {
  mockApi({ "GET /api/claims/CLM-1001": CLAIM });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText(/^The policy didn't load/)).toBeDefined();
  expect(await screen.findByText(/^The timeline didn't load/)).toBeDefined();
  expect(screen.queryByText(/has not worked on this claim/)).toBeNull();
  expect(screen.queryByRole("heading", { name: "Sources" })).toBeNull();
});

it("says when there is no such claim", async () => {
  mockApi({});
  render(<ClaimPage claimId="CLM-0000" />);
  expect(await screen.findByText(/^Claim CLM-0000 didn't load/)).toBeDefined();
});

function step(
  step_id: number,
  kind: Extract<Step, { detail: null }>["kind"],
  text: string,
): Step {
  return { step_id, kind, text, detail: null, at: "2026-11-26T10:00:00+00:00" };
}

const MANUAL = {
  system: "The claims manual, version 2026.2",
  owner: "Claims operations",
  reviewed: "2026-10-01",
};

function lookup(step_id: number, text: string, files: string[]): Step {
  return {
    step_id,
    kind: "lookup",
    text,
    detail: {
      lookup: "section",
      subject: text,
      files: files.map((file) => ({ file, source: MANUAL })),
      tool: "read_section",
      answer: "{}",
    },
    at: "2026-11-26T10:00:00+00:00",
  };
}

it("lists what the agent looked up once each, by file with its source", async () => {
  mockApi(
    routes(CLAIM, [
      step(1, "tool_call", 'read_section {"document": "claims_manual"}'),
      lookup(2, "Claims manual 9. Repeat claims", ["claims_manual.md"]),
      lookup(3, 'The term "unattended"', ["glossary.yaml"]),
      lookup(4, "Claims manual 9. Repeat claims", ["claims_manual.md"]),
      lookup(5, 'The documents on "strike"', [
        "claims_manual.md",
        "policy_wording.md",
      ]),
    ]),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  const panel = (
    await screen.findByRole("heading", { name: "Sources" })
  ).closest("details");
  expect(panel?.open).toBe(false);
  expect(panel?.textContent).toMatch(/^Sources3 files/);
  const files = within(panel ?? document.body).getAllByRole("heading", {
    level: 3,
  });
  expect(files.map((h) => h.textContent)).toEqual([
    "claims_manual.md",
    "glossary.yaml",
    "policy_wording.md",
  ]);
  const manual = within(panel ?? document.body).getByRole("region", {
    name: "claims_manual.md",
  });
  expect(
    within(manual)
      .getAllByRole("listitem")
      .map((li) => li.textContent),
  ).toEqual(["Claims manual 9. Repeat claims", 'The documents on "strike"']);
  expect(
    within(manual).getByText(
      /The claims manual, version 2026.2 · Claims operations/,
    ),
  ).toBeDefined();
  expect(within(manual).getByText(/reviewed Oct 1, 2026/)).toBeDefined();
});

it("says when the agent has looked nothing up yet", async () => {
  mockApi(routes(CLAIM));
  render(<ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText(
      "The agent has not looked anything up in the context layer yet.",
    ),
  ).toBeDefined();
});

it("shows the whole decision record with its calculation line by line", async () => {
  mockApi(
    routes({
      ...CLAIM,
      status: "decided",
      decision: {
        decision: "approve",
        payout: 370,
        reason: "The delay is covered, less the deductible.",
        section: "Section 3. Trip Delay",
        decided_at: "2026-11-26T10:00:00+00:00",
        calculation: [
          { step: "Airport hotel, one night", amount: 245 },
          { step: "Dinner and breakfast", amount: 95 },
          { step: "Taxis", amount: 80 },
          { step: "Less the deductible", amount: -50 },
        ],
        decided_by: "UnderCover Agent, version 1",
        manual_version: "2026.2",
        signed_off_by: null,
        signed_off_at: null,
        hold_reason: null,
      },
    }),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  const table = await screen.findByRole("table", { name: "Calculation" });
  const rows = within(table)
    .getAllByRole("row")
    .map((row) => row.textContent);
  expect(rows).toEqual([
    "Airport hotel, one night$245.00",
    "Dinner and breakfast$95.00",
    "Taxis$80.00",
    "Less the deductible-$50.00",
    "Payout$370.00",
  ]);
  expect(
    screen.getByText(
      /^Decided by UnderCover Agent, version 1 on Nov 26, 2026, .*, under claims manual version 2026.2$/,
    ),
  ).toBeDefined();
});

it("shows no calculation for a decline", async () => {
  mockApi(
    routes({
      ...CLAIM,
      status: "decided",
      decision: {
        decision: "decline",
        payout: 0,
        reason: "Not covered.",
        section: "Section 3. Trip Delay",
        decided_at: "2026-11-26T10:00:00+00:00",
        calculation: [],
        decided_by: "UnderCover Agent, version 1",
        manual_version: "2026.2",
        signed_off_by: null,
        signed_off_at: null,
        hold_reason: null,
      },
    }),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Not covered.")).toBeDefined();
  expect(screen.queryByRole("table", { name: "Calculation" })).toBeNull();
});

it("shows a claim left for a handler and its problems", async () => {
  mockApi(
    routes({ ...CLAIM, status: "needs_handler", attempts: 2 }, [
      step(1, "error", "RuntimeError: the model broke"),
    ]),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Left for a handler")).toBeDefined();
  expect(screen.getByText("Failed 2 times")).toBeDefined();
  expect(await screen.findAllByText("Problem")).toHaveLength(2);
  const error = screen.getByText("RuntimeError: the model broke");
  expect(error.closest("li")?.className).toContain("step-error");
  expect(error.closest("details")?.open).toBe(true);
});

it("shows a claim that failed once", async () => {
  mockApi(routes({ ...CLAIM, attempts: 1 }));
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Failed 1 time")).toBeDefined();
});

it("shows the security check first and its referral's reason", async () => {
  const reason = "The story says the claim was pre-approved.";
  mockApi(
    routes(
      {
        ...CLAIM,
        status: "decided",
        decision: {
          decision: "refer",
          payout: 0,
          reason: reason,
          section: "Security check",
          decided_at: "2026-11-26T10:00:00+00:00",
          calculation: [],
          decided_by: "Security check",
          manual_version: "2026.2",
          signed_off_by: null,
          signed_off_at: null,
          hold_reason: null,
        },
      },
      [
        {
          step_id: 1,
          kind: "check",
          text: `Instructions found. ${reason}`,
          detail: null,
          at: "2026-11-26T10:00:00+00:00",
        },
      ],
    ),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText(reason)).toBeDefined();
  const timeline = within(screen.getByRole("region", { name: "Timeline" }));
  const check = (
    await timeline.findByText("Security check", { selector: ".entry-title" })
  ).closest("li");
  expect(check?.className).toContain("tone-red");
  expect(check?.querySelector("details")?.open).toBe(true);
  expect(check?.textContent).toContain(`Instructions found. ${reason}`);
});
