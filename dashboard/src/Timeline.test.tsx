import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim, Decision, Step } from "./api";
import { ClaimPage } from "./ClaimPage";
import {
  CLAIM,
  DANA,
  heldBack,
  MARCUS,
  mockApi,
  POLICY,
  renderAs,
} from "./testApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const STEPS: Step[] = [
  {
    step_id: 1,
    kind: "message",
    text: "Reading the claim.",
    detail: null,
    at: "2026-11-26T10:00:01+00:00",
  },
  {
    step_id: 2,
    kind: "tool_call",
    text: 'get_claim {"claim_id": "CLM-1001"}',
    detail: null,
    at: "2026-11-26T10:00:02+00:00",
  },
  {
    step_id: 3,
    kind: "tool_result",
    text: 'get_claim: {"claim_id": "CLM-1001"}',
    detail: null,
    at: "2026-11-26T10:00:03+00:00",
  },
];

const APPROVAL: Decision = {
  decision: "approve",
  payout: 1250,
  reason: "Covered.",
  section: "Section 5. Baggage and Personal Effects",
  decided_at: "2026-11-26T10:00:00+00:00",
  calculation: [],
  decided_by: "UnderCover Agent, version 1",
  manual_version: "2026.2",
  signed_off_by: null,
  signed_off_at: null,
  hold_reason: null,
};

const OVER_LIMIT: Claim = {
  ...CLAIM,
  status: "awaiting_signoff",
  decision: APPROVAL,
};

it("shows the agent's steps in order", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": STEPS,
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Reading the claim.")).toBeDefined();
  const entry = screen.getByText("Read the claim").closest("li");
  const items = [...(entry?.querySelectorAll("li") ?? [])].map(
    (li) => li.textContent,
  );
  expect(items[0]).toMatch(/\d\d:00:01 Agent/);
  expect(items[1]).toContain("Tool call");
  expect(items[2]).toContain("Result");
  expect(entry?.querySelector("details")?.open).toBe(false);
  expect(screen.getByText("get_claim")).toBeDefined();
});

it("says when the agent has not started", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText("The agent has not worked on this claim yet."),
  ).toBeDefined();
});

it("polls while the claim is in progress and stops after", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routes: Record<string, unknown> = {
    "GET /api/claims/CLM-1001": { ...CLAIM, status: "in_progress" },
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  };
  const fetchMock = mockApi(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Working")).toBeDefined();
  routes["GET /api/claims/CLM-1001/steps"] = STEPS;
  routes["GET /api/claims/CLM-1001"] = { ...CLAIM, status: "decided" };
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(await screen.findByText("Reading the claim.")).toBeDefined();
  expect(screen.queryByText("Working")).toBeNull();
  const calls = fetchMock.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(6000));
  expect(fetchMock.mock.calls).toHaveLength(calls);
});

it("lets Dana sign off a payout over the limit, which pays it", async () => {
  const fetchMock = mockApi({
    "GET /api/claims/CLM-1001": OVER_LIMIT,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
    "POST /api/claims/CLM-1001/sign-off": {
      ...OVER_LIMIT,
      status: "decided",
      decision: {
        ...OVER_LIMIT.decision,
        signed_off_by: "HND-01",
        signed_off_at: "2026-11-26T12:05:00+00:00",
      },
      payment: {
        amount: 1250,
        paid_by: "Dana Whitfield",
        paid_at: "2026-11-26T12:05:00+00:00",
        signed_off_by: "HND-01",
        signed_off_at: "2026-11-26T12:05:00+00:00",
      },
    },
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Sign-off needed")).toBeDefined();
  expect(screen.queryByRole("combobox")).toBeNull();
  fireEvent.click(
    screen.getByRole("button", {
      name: "Sign off $1,250.00 as Dana Whitfield",
    }),
  );
  expect(
    await screen.findByText(/^Signed off by Dana Whitfield on/),
  ).toBeDefined();
  expect(
    screen.getByText(/^Paid \$1,250\.00 by Dana Whitfield on/),
  ).toBeDefined();
  expect(screen.getAllByText("Decided").length).toBeGreaterThan(0);
  expect(screen.queryByText("Sign-off needed")).toBeNull();
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(post?.[1]?.body).toBe("{}");
});

it("sends one sign-off however often its button is clicked", async () => {
  const signedOff = heldBack<Claim>();
  const fetchMock = mockApi({
    "GET /api/claims/CLM-1001": OVER_LIMIT,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
    "POST /api/claims/CLM-1001/sign-off": signedOff.promise,
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  const button = await screen.findByRole<HTMLButtonElement>("button", {
    name: /^Sign off/,
  });
  fireEvent.change(screen.getByLabelText("Note to the agent"), {
    target: { value: "Look again" },
  });
  act(() => {
    button.click();
    button.click();
  });
  expect(button.textContent).toBe("Signing off");
  expect(button.getAttribute("aria-busy")).toBe("true");
  expect(button.disabled).toBe(true);
  expect(screen.getByRole("button", { name: "Send back" })).toHaveProperty(
    "disabled",
    true,
  );
  signedOff.reject(new Error("The database is down"));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The sign-off did not go through: The database is down",
  );
  expect(button.textContent).toBe("Sign off $1,250.00 as Dana Whitfield");
  expect(button.disabled).toBe(false);
  expect(
    fetchMock.mock.calls.filter(([, init]) => init?.method === "POST"),
  ).toHaveLength(1);
});

it("says the approval limit asked for the sign-off", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": OVER_LIMIT,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText(/over the limit the agent may pay alone/),
  ).toBeDefined();
  expect(screen.queryByText(/The Gateway refused/)).toBeNull();
});

it("says when the Gateway refused the payment", async () => {
  const held: Claim = {
    ...OVER_LIMIT,
    decision: {
      ...APPROVAL,
      payout: 1500,
      hold_reason: "Refused by the Gateway: Tool Execution Denied",
    },
  };
  mockApi({
    "GET /api/claims/CLM-1001": held,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText(
      /The Gateway refused the payment: Refused by the Gateway: Tool Execution Denied\./,
    ),
  ).toBeDefined();
  expect(
    screen.queryByText(/over the limit the agent may pay alone/),
  ).toBeNull();
});

it("tells Marcus why he can't sign off, with the button disabled", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": OVER_LIMIT,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAs(MARCUS, <ClaimPage claimId="CLM-1001" />);
  const button = await screen.findByRole("button", {
    name: "Sign off $1,250.00",
  });
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect(
    screen.getByText(/sign off payouts over the limit can do this/),
  ).toBeDefined();
  expect(screen.queryByRole("combobox")).toBeNull();
});

it("says when the sign-off fails", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": OVER_LIMIT,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Sign off $1,250.00 as Dana Whitfield",
    }),
  );
  expect(
    await screen.findByText(/The sign-off did not go through/),
  ).toBeDefined();
});

const AT = "2026-11-26T10:00:00+00:00";

const LOOKUP: Extract<Step, { kind: "lookup" }> = {
  step_id: 1,
  kind: "lookup",
  text: 'The term "unattended"',
  detail: {
    lookup: "term",
    subject: 'The term "unattended"',
    files: [
      {
        file: "glossary.yaml",
        source: {
          system: "The policy wording, version 2026.1",
          owner: "Legal",
          reviewed: "2026-09-01",
        },
      },
    ],
    tool: "undercover-context___lookup_term",
    answer: '{"term": "Unattended"}',
  },
  at: AT,
};

const EVERY_KIND: Step[] = [
  LOOKUP,
  {
    step_id: 2,
    kind: "memory_search",
    text: '"earlier delays": found 1 memories',
    detail: {
      memory: "search",
      query: "earlier delays",
      memories: ["Maya Patel claimed a trip delay in Lisbon."],
    },
    at: AT,
  },
  {
    step_id: 3,
    kind: "memory_save",
    text: "Claim CLM-1001 under trip_delay.\nDecision on CLM-1001: approve.",
    detail: null,
    at: AT,
  },
  {
    step_id: 4,
    kind: "refusal",
    text: "record_decision: Refused (422): Claims manual section 14: the decision record needs a reason",
    detail: { by: "the app" },
    at: AT,
  },
  {
    step_id: 5,
    kind: "refusal",
    text: "undercover-app___get_claim_history: Refused by the Gateway: Tool Execution Denied",
    detail: { by: "the Gateway" },
    at: AT,
  },
];

it("shows each kind of step, with refusals standing out", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": EVERY_KIND,
  });
  render(<ClaimPage claimId="CLM-1001" />);
  const looked = await screen.findByText("Looked up");
  const lookup = looked.closest("li");
  expect(lookup?.textContent).toContain(
    'The term "unattended" from glossary.yaml',
  );
  expect(lookup?.textContent).toContain('{"term": "Unattended"}');
  expect(screen.getByText("Searched memory")).toBeDefined();
  expect(
    screen.getByText("Maya Patel claimed a trip delay in Lisbon."),
  ).toBeDefined();
  expect(screen.getAllByText("Saved to memory")).toHaveLength(2);
  const app = screen.getByText("Refused by the app").closest("li");
  expect(app?.className).toContain("step-refusal");
  expect(app?.textContent).toContain("Claims manual section 14");
  const gateway = screen.getByText("Refused by the Gateway").closest("li");
  expect(gateway?.className).toContain("step-refusal");
  expect(gateway?.textContent).toContain("Tool Execution Denied");
});

it("says when a lookup found nothing", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [
      { ...LOOKUP, detail: { ...LOOKUP.detail, files: [] } },
    ],
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("found nothing")).toBeDefined();
});

it("keeps an opened stage open as the page polls", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routes: Record<string, unknown> = {
    "GET /api/claims/CLM-1001": { ...CLAIM, status: "in_progress" },
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": STEPS,
    "GET /api/claims/CLM-1001/work": {
      working_since: null,
      seconds: 0,
      cost: 0,
    },
  };
  mockApi(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  const stage = (await screen.findByText("Read the claim")).closest("details");
  if (!stage) throw new Error("The stage doesn't open");
  stage.open = true;
  routes["GET /api/claims/CLM-1001/steps"] = [
    ...STEPS,
    { ...LOOKUP, step_id: 4, at: "2026-11-26T10:00:04+00:00" },
  ];
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(await screen.findByText("Checked the rules")).toBeDefined();
  expect(screen.getByText("Read the claim").closest("details")).toBe(stage);
  expect(stage.open).toBe(true);
});

it("gives the date again when the day changes", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [
      ...STEPS,
      { ...LOOKUP, step_id: 4, at: "2026-11-28T10:00:00+00:00" },
    ],
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("Nov 26, 2026")).toBeDefined();
  expect(screen.getByText("Nov 28, 2026")).toBeDefined();
});
