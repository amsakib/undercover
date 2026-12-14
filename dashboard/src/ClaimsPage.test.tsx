import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ClaimRow, Run } from "./api";
import { ClaimsPage } from "./ClaimsPage";
import {
  DANA,
  heldBack,
  MARCUS,
  mockApi,
  playDialogs,
  renderAs,
  ROW,
  RUN,
} from "./testApi";

beforeEach(playDialogs);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const HELD = { decision: "approve", payout: 1250 } as const;

/** One claim in each of these states, numbered from CLM-1001. */
const CLAIMS: ClaimRow[] = (
  [
    { status: "waiting" },
    { status: "in_progress" },
    { status: "awaiting_signoff", decision: HELD },
    { status: "awaiting_signoff", decision: { ...HELD, payout: 2000 } },
    { status: "needs_handler" },
    { status: "decided", decision: { decision: "approve", payout: 380 } },
    { status: "decided", decision: { decision: "decline", payout: 0 } },
    { status: "decided", decision: { decision: "refer", payout: 0 } },
  ] satisfies Partial<ClaimRow>[]
).map((claim, i) => ({
  ...ROW,
  claim_id: `CLM-${String(1001 + i)}`,
  ...claim,
}));

const FINISHED: Run = {
  ...RUN,
  status: "finished",
  unfinished: [],
  summary: {
    approved: 2,
    declined: 1,
    referred: 1,
    awaiting_signoff: [{ claim_id: "CLM-1003", payout: 1250 }],
    sent_back: ["CLM-1007"],
    needs_handler: ["CLM-1004"],
    stopped: ["CLM-1008"],
    in_progress: ["CLM-1005", "CLM-1006"],
    not_started: ["CLM-1009"],
  },
};

async function shown(
  claims: ClaimRow[] = CLAIMS,
  run: Run | null = null,
  handler = DANA,
) {
  const fetchMock = mockApi({
    "GET /api/claims": claims,
    "GET /api/dispatches/latest": run,
  });
  renderAs(handler, <ClaimsPage />);
  await screen.findByRole("table", { name: "Claims" });
  return fetchMock;
}

function listed() {
  return within(screen.getByRole("table", { name: "Claims" }))
    .getAllByRole("row")
    .slice(1);
}

function tabs() {
  return within(
    screen.getByRole("group", { name: "Claims by where they stand" }),
  )
    .getAllByRole("button")
    .map((button) => button.textContent);
}

function strip() {
  return within(screen.getByRole("region", { name: "Dispatch" }));
}

it("lists every claim with who it's from, its status and its decision", async () => {
  await shown();
  const rows = listed().map((row) => row.textContent);
  expect(rows).toHaveLength(8);
  expect(rows[0]).toBe(
    "Flight home canceledMaya Patel · Trip delay · CLM-1001$420.00Waiting",
  );
  expect(rows[2]).toContain("Waiting for sign-offApproved$1,250.00Review");
  expect(rows[5]).toContain("DecidedApproved$380.00");
  expect(rows[6]).toMatch(/DecidedDeclined$/);
  expect(within(listed()[0]).getByRole("link").getAttribute("href")).toBe(
    "#/claims/CLM-1001",
  );
  expect(
    screen.getByRole("link", { name: "Review CLM-1005" }).getAttribute("href"),
  ).toBe("#/claims/CLM-1005");
});

it("counts the claims under each tab, and shows a tab's claims", async () => {
  await shown();
  expect(tabs()).toEqual([
    "All 8",
    "Needs you 3",
    "Working 1",
    "Waiting 1",
    "Decided 2",
    "Referred 1",
  ]);
  fireEvent.click(screen.getByRole("button", { name: /^Needs you/ }));
  expect(listed()).toHaveLength(3);
  expect(
    screen
      .getByRole("button", { name: /^Needs you/ })
      .getAttribute("aria-pressed"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: /^All/ }));
  expect(listed()).toHaveLength(8);
});

it("says when nothing needs the handler", async () => {
  await shown([ROW]);
  fireEvent.click(screen.getByRole("button", { name: "Needs you 0" }));
  expect(screen.getByText("Nothing needs you right now.")).toBeDefined();
});

it("adds up the payouts held, and opens the first", async () => {
  await shown();
  const held = screen.getByRole("region", { name: "Payouts held" });
  expect(held.textContent).toBe(
    "2 payouts need a sign-off, $3,250.00 held.Review",
  );
  expect(within(held).getByRole("link").getAttribute("href")).toBe(
    "#/claims/CLM-1003",
  );
});

it("tells a handler who can't sign off the payouts held", async () => {
  await shown(CLAIMS, null, MARCUS);
  expect(
    screen.getByRole("region", { name: "Payouts held" }).textContent,
  ).toContain("Only a handler who can sign off payouts over the limit");
});

it("has no banner when no payout is held, and no strip before a dispatch", async () => {
  await shown([ROW]);
  expect(screen.queryByRole("region", { name: "Payouts held" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Dispatch" })).toBeNull();
});

it("shows how far the dispatch has got, with the time counting up", async () => {
  vi.useFakeTimers({
    shouldAdvanceTime: true,
    now: new Date("2026-12-01T10:01:00Z"),
  });
  const claims = RUN.claims.map(({ claim_id, status, decision }) => ({
    ...ROW,
    claim_id,
    status,
    decision,
  }));
  const fetchMock = await shown(claims, RUN);
  const line = strip();
  expect(line.getByRole("heading", { name: "Current dispatch" })).toBeDefined();
  expect(line.getByText("1 of 3 done, 1 working")).toBeDefined();
  expect(
    line.getByRole<HTMLProgressElement>("progressbar", { name: "Claims done" })
      .value,
  ).toBe(1);
  expect(line.getByText(/^1m 0s ·/).textContent).toBe("1m 0s · $0.01");
  expect(listed()[0].textContent).toContain("40s");
  expect(listed()[1].textContent).toContain("58s");
  expect(line.queryByRole("list", { name: "Summary" })).toBeNull();

  const reads = fetchMock.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(fetchMock.mock.calls).toHaveLength(reads);
  expect(listed()[1].textContent).toContain("59s");
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(fetchMock.mock.calls.length).toBeGreaterThan(reads);
});

it("shows only the dispatch's claims when asked", async () => {
  await shown(CLAIMS, RUN);
  expect(listed()).toHaveLength(8);
  fireEvent.click(
    strip().getByRole("button", { name: "Show only its claims" }),
  );
  expect(listed()).toHaveLength(3);
  expect(tabs()[0]).toBe("All 3");
  fireEvent.click(strip().getByRole("button", { name: "Show every claim" }));
  expect(listed()).toHaveLength(8);
});

it("sums up a finished dispatch, with the details a click away", async () => {
  await shown(CLAIMS, FINISHED);
  expect(
    strip().getByRole("heading", { name: "Latest dispatch" }),
  ).toBeDefined();
  expect(strip().getByText(/^1m 35s ·/)).toBeDefined();
  expect(strip().queryByRole("progressbar")).toBeNull();
  fireEvent.click(strip().getByText("Details"));
  expect(strip().getByText(/with 3 claim agents at once on/)).toBeDefined();
  const summary = within(strip().getByRole("list", { name: "Summary" }));
  expect(summary.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    "2 approved, 1 declined, 1 referred",
    "CLM-1003: $1,250.00 waiting for a handler's sign-off",
    "Sent back to the agent: CLM-1007",
    "Left for a handler: CLM-1004",
    "Stopped: CLM-1008",
    "Still in progress: CLM-1005, CLM-1006",
    "Not started: CLM-1009",
  ]);
  expect(summary.getByText("CLM-1006").getAttribute("href")).toBe(
    "#/claims/CLM-1006",
  );
});

it("says why a dispatch stopped", async () => {
  await shown([ROW], {
    ...RUN,
    status: "stopped",
    stop_reason: "The agent stopped answering",
  });
  expect(
    strip().getByText("Why it stopped: The agent stopped answering"),
  ).toBeDefined();
});

it("says when a dispatch had no claims", async () => {
  await shown([ROW], { ...FINISHED, claims: [] });
  expect(
    strip().getByText("No claims were waiting or in progress"),
  ).toBeDefined();
});

it.each([
  ["the backend is down", () => Promise.reject(new Error("offline"))],
  [
    "the dispatch can't be read",
    (input: string) =>
      Promise.resolve(
        input === "/api/dispatches/latest"
          ? new Response("{}", { status: 500 })
          : new Response(JSON.stringify([ROW])),
      ),
  ],
])("says when %s", async (_, answer) => {
  vi.stubGlobal("fetch", vi.fn(answer));
  render(<ClaimsPage />);
  expect(
    await screen.findByText(/^The backend is not responding/),
  ).toBeDefined();
});

/** Open the dialog that starts a dispatch, and wait for its numbers. */
async function startForm() {
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  const dialog = within(
    screen.getByRole("dialog", { name: "Start a dispatch" }),
  );
  const agents = dialog.getByRole<HTMLInputElement>("spinbutton", {
    name: /Claim agents at once/,
  });
  await vi.waitFor(() => {
    expect(agents.value).toBe("3");
  });
  const limit = dialog.getByRole<HTMLInputElement>("spinbutton", {
    name: /Claims to work/,
  });
  const submit = () => {
    fireEvent.click(dialog.getByRole("button", { name: "Start dispatch" }));
  };
  return { dialog, agents, limit, submit };
}

it.each([
  ["5", "2", { concurrency: 5, max_claims: 2 }, /At most, oldest first/],
  ["3", "", { concurrency: 3, max_claims: null }, /Every claim will be worked/],
])(
  "starts a dispatch of %s agents on %j claims",
  async (agents, limit, sent, hint) => {
    const fetchMock = mockApi({
      "GET /api/claims": [ROW],
      "GET /api/dispatches/latest": null,
      "POST /api/dispatches/start": { status: "accepted" },
    });
    render(<ClaimsPage />);
    const form = await startForm();
    expect(form.agents.max).toBe("25");
    expect(form.limit.value).toBe("5");
    fireEvent.change(form.agents, { target: { value: agents } });
    fireEvent.change(form.limit, { target: { value: limit } });
    expect(form.dialog.getByText(hint)).toBeDefined();
    form.submit();
    await vi.waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    const start = fetchMock.mock.calls.find(
      ([path]) => path === "/api/dispatches/start",
    );
    expect(start?.[1]?.body).toBe(JSON.stringify(sent));
  },
);

it("shows why a start failed, until the dialog is opened again", async () => {
  const fetchMock = await shown([ROW]);
  const form = await startForm();
  const detail = "A dispatch or evaluation is already running";
  fetchMock.mockImplementationOnce(() =>
    Promise.resolve(new Response(JSON.stringify({ detail }), { status: 409 })),
  );
  form.submit();
  expect(await form.dialog.findByText(detail)).toBeDefined();
  fireEvent.click(form.dialog.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  await startForm();
  expect(screen.queryByText(detail)).toBeNull();
});

it("starts one dispatch however often it's asked, and waits for it in the dialog", async () => {
  const answer = heldBack();
  const fetchMock = mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
    "POST /api/dispatches/start": answer.promise,
  });
  render(<ClaimsPage />);
  const form = await startForm();
  fireEvent.change(form.limit, { target: { value: "2" } });
  const entered = screen.getByRole("form", { name: "Start a dispatch" });
  fireEvent.submit(entered);
  fireEvent.submit(entered);
  const starting = form.dialog.getByRole("button", { name: "Starting" });
  expect(starting.getAttribute("aria-busy")).toBe("true");
  const dialog = screen.getByRole("dialog");
  expect(fireEvent.keyDown(dialog, { key: "Escape" })).toBe(false);
  fireEvent(dialog, new Event("cancel", { cancelable: true }));
  fireEvent.click(form.dialog.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("dialog")).toBe(dialog);

  answer.reject(new Error("The agent's service is not running"));
  expect((await form.dialog.findByRole("alert")).textContent).toBe(
    "The agent's service is not running",
  );
  expect(form.limit.value).toBe("2");
  expect(
    fetchMock.mock.calls.filter(([, init]) => init?.method === "POST"),
  ).toHaveLength(1);
  expect(fireEvent.keyDown(dialog, { key: "Escape" })).toBe(true);
  fireEvent(dialog, new Event("cancel", { cancelable: true }));
  expect(screen.queryByRole("dialog")).toBeNull();
});
