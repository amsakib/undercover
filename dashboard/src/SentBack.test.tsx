import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim, Decision, SentBackDecision, Step } from "./api";
import { ClaimPage } from "./ClaimPage";
import {
  CLAIM,
  DANA,
  MARCUS,
  mockApi,
  POLICY,
  renderAs,
  type Routes,
} from "./testApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const NOTE = "The receipt covers two nights, but the delay was one.";

const APPROVAL: Decision = {
  decision: "approve",
  payout: 1250,
  calculation: [{ step: "Hotel", amount: 1250 }],
  section: "Section 3. Trip Delay",
  reason: "Both nights are covered.",
  decided_by: "UnderCover Agent, version 1",
  decided_at: "2026-11-26T10:00:00+00:00",
  manual_version: "2026.2",
  signed_off_by: null,
  signed_off_at: null,
  hold_reason: null,
};

const HELD: Claim = {
  ...CLAIM,
  status: "awaiting_signoff",
  decision: APPROVAL,
};

const SENT: SentBackDecision = {
  sent_back_id: 1,
  decision: APPROVAL,
  note: NOTE,
  sent_back_by: "HND-01",
  sent_back_by_name: "Dana Whitfield",
  sent_back_at: "2026-11-26T11:00:00+00:00",
};

const SENT_BACK: Claim = {
  ...CLAIM,
  status: "sent_back",
  sent_back: [SENT],
};

const NOTED: Step = {
  step_id: 1,
  kind: "sent_back",
  text: NOTE,
  detail: { sent_back_by: "Dana Whitfield" },
  at: "2026-11-26T11:00:00+00:00",
};

function routes(claim: Claim, steps: Step[] = []): Routes {
  return {
    "GET /api/claims/CLM-1001": claim,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": steps,
  };
}

function button(name: string | RegExp) {
  return screen.findByRole<HTMLButtonElement>("button", { name });
}

function noteBox() {
  return screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Note to the agent",
  });
}

it("sends a claim back with a note, which the button needs", async () => {
  const fetchMock = mockApi({
    ...routes(HELD),
    "POST /api/claims/CLM-1001/send-back": SENT_BACK,
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  const send = await button("Send back");
  expect((await button(/^Sign off/)).disabled).toBe(false);
  expect(send.disabled).toBe(true);
  fireEvent.change(noteBox(), { target: { value: "   " } });
  expect(send.disabled).toBe(true);
  fireEvent.change(noteBox(), { target: { value: ` ${NOTE} ` } });
  expect(screen.getByText("55 of 1000 characters")).toBeDefined();
  expect(noteBox().maxLength).toBe(1000);
  fireEvent.click(send);
  expect(
    await screen.findByText(/the next dispatch will/, { exact: false }),
  ).toBeDefined();
  const sent = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(sent?.[1]?.body).toBe(JSON.stringify({ note: NOTE }));
  expect(screen.queryByText("Sign-off needed")).toBeNull();
});

it("disables both answers for Marcus, saying why", async () => {
  mockApi(routes(HELD));
  renderAs(MARCUS, <ClaimPage claimId="CLM-1001" />);
  expect((await button(/^Sign off/)).disabled).toBe(true);
  expect((await button("Send back")).disabled).toBe(true);
  expect(noteBox().disabled).toBe(true);
  expect(
    screen.getByText(/sign off payouts over the limit can do this/),
  ).toBeDefined();
});

it("says when the claim was not sent back", async () => {
  mockApi(routes(HELD));
  renderAs(DANA, <ClaimPage claimId="CLM-1001" />);
  const send = await button("Send back");
  fireEvent.change(noteBox(), { target: { value: NOTE } });
  fireEvent.click(send);
  expect(
    await screen.findByText(/^The claim was not sent back: /),
  ).toBeDefined();
});

it("shows each decision sent back beside the current one, and the step", async () => {
  mockApi(
    routes(
      {
        ...SENT_BACK,
        status: "decided",
        decision: { ...APPROVAL, payout: 420, reason: "One night is covered." },
      },
      [NOTED],
    ),
  );
  render(<ClaimPage claimId="CLM-1001" />);
  const region = await screen.findByRole("region", {
    name: "Decisions sent back",
  });
  const sent = within(region);
  expect(sent.getByText(NOTE)).toBeDefined();
  expect(
    sent.getByText(/^Sent back by Dana Whitfield on Nov 26, 2026/),
  ).toBeDefined();
  expect(sent.getByText("Both nights are covered.")).toBeDefined();
  expect(sent.getByText("Approved")).toBeDefined();
  expect(screen.getByText("One night is covered.")).toBeDefined();
  const step = (await screen.findByText("Sent back by Dana Whitfield")).closest(
    "li",
  );
  expect(step?.closest("details")?.open).toBe(true);
  expect(step?.textContent).toContain(NOTE);
});

it("shows no decisions sent back when there are none", async () => {
  mockApi(routes(HELD));
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByText("Sign-off needed");
  expect(
    screen.queryByRole("region", { name: "Decisions sent back" }),
  ).toBeNull();
});

it("refreshes a claim sent back until the agent decides it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const found = routes(SENT_BACK, [NOTED]);
  mockApi(found);
  render(<ClaimPage claimId="CLM-1001" />);
  expect(
    await screen.findByText(/has not decided the claim again yet/),
  ).toBeDefined();
  found["GET /api/claims/CLM-1001"] = {
    ...SENT_BACK,
    status: "decided",
    decision: { ...APPROVAL, decision: "decline", payout: 0, calculation: [] },
  };
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(await screen.findAllByText("Declined")).toHaveLength(2);
  expect(screen.queryByText(/the next dispatch will/)).toBeNull();
});
