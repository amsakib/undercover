import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ClaimRow } from "./api";
import { QueuePage } from "./QueuePage";
import { mockApi, ROW, RUN } from "./testApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const STATUSES: ClaimRow["status"][] = [
  "waiting",
  "in_progress",
  "awaiting_signoff",
  "decided",
  "sent_back",
];

function queue(): ClaimRow[] {
  return Array.from({ length: 25 }, (_, i) => ({
    ...ROW,
    claim_id: `CLM-${String(1001 + i)}`,
    status: STATUSES[i % 5] ?? "waiting",
  }));
}

function table() {
  return within(screen.getByRole("table", { name: "Claims queue" }));
}

function cards() {
  return within(screen.getByRole("list", { name: "Claims by status" }));
}

it("lists every claim with its customer, status and decision", async () => {
  mockApi({ "GET /api/claims": queue(), "GET /api/dispatches/latest": null });
  render(<QueuePage />);
  expect(await screen.findByText("CLM-1001")).toBeDefined();
  expect(table().getAllByRole("row")).toHaveLength(26);
  expect(table().getAllByText("Maya Patel")).toHaveLength(25);
  expect(table().getAllByText("Waiting")).toHaveLength(5);
  expect(table().getAllByText("In progress")).toHaveLength(5);
  expect(table().getAllByText("Waiting for sign-off")).toHaveLength(5);
  expect(table().getAllByText("Decided")).toHaveLength(5);
  expect(table().getAllByText("Sent back")).toHaveLength(5);
  expect(table().getAllByText("$420.00")).toHaveLength(25);
  expect(table().getAllByText("None yet")).toHaveLength(25);
  expect(screen.getByText("CLM-1001").getAttribute("href")).toBe(
    "#/claims/CLM-1001",
  );
});

it("counts the claims in each status on the cards", async () => {
  mockApi({ "GET /api/claims": queue(), "GET /api/dispatches/latest": null });
  render(<QueuePage />);
  await screen.findByText("CLM-1001");
  expect(
    cards()
      .getAllByRole("listitem")
      .map((li) => li.textContent),
  ).toEqual([
    "25Claims",
    "5Waiting",
    "5In progress",
    "5Waiting for sign-off",
    "5Sent back",
    "0Stopped",
    "0Left for a handler",
    "5Decided",
  ]);
});

it("shows a claim's decision and payout", async () => {
  mockApi({
    "GET /api/claims": [
      {
        ...ROW,
        status: "decided",
        decision: { decision: "approve", payout: 380 },
      },
      {
        ...ROW,
        claim_id: "CLM-1002",
        status: "decided",
        decision: { decision: "decline", payout: 0 },
      },
    ],
    "GET /api/dispatches/latest": null,
  });
  render(<QueuePage />);
  const approved = within(await screen.findByRole("row", { name: /CLM-1001/ }));
  expect(approved.getByText("Approved")).toBeDefined();
  expect(approved.getByText("$380.00")).toBeDefined();
  const declined = within(screen.getByRole("row", { name: /CLM-1002/ }));
  expect(declined.getByText("Declined")).toBeDefined();
  expect(declined.getByText("$0.00")).toBeDefined();
});

it("refreshes the queue", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
  });
  render(<QueuePage />);
  await screen.findByText("CLM-1001");
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2);
});

it("says when the backend is down", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<QueuePage />);
  expect(
    await screen.findByText("The backend is not responding."),
  ).toBeDefined();
});

function runPanel() {
  return within(screen.getByRole("region", { name: "Dispatch" }));
}

it("shows the current dispatch's claims, cost and time", async () => {
  mockApi({ "GET /api/claims": [ROW], "GET /api/dispatches/latest": RUN });
  render(<QueuePage />);
  expect(
    await screen.findByRole("heading", { name: "Current dispatch" }),
  ).toBeDefined();
  expect(
    runPanel().getByText(
      "3 claim agents at once · Working · openai/gpt-6-luna",
    ),
  ).toBeDefined();
  const rows = within(
    runPanel().getByRole("table", { name: "Dispatch claims" }),
  ).getAllByRole("row");
  expect(rows).toHaveLength(4);
  const first = within(rows[1]);
  expect(first.getByText("CLM-1001").getAttribute("href")).toBe(
    "#/claims/CLM-1001",
  );
  expect(first.getByText("Approved")).toBeDefined();
  expect(first.getByText("40s")).toBeDefined();
  expect(within(rows[3]).getByText("Not yet")).toBeDefined();
  expect(runPanel().getByText("1m 35s")).toBeDefined();
  expect(runPanel().getAllByText("$0.0123")).toHaveLength(2);
  expect(runPanel().queryByRole("list", { name: "Summary" })).toBeNull();
});

it("shows the summary of a finished dispatch", async () => {
  mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": {
      ...RUN,
      status: "finished",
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
    },
  });
  render(<QueuePage />);
  expect(
    await screen.findByRole("heading", { name: "Last dispatch" }),
  ).toBeDefined();
  const summary = within(runPanel().getByRole("list", { name: "Summary" }));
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
  mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": {
      ...RUN,
      status: "stopped",
      stop_reason: "The agent stopped answering",
    },
  });
  render(<QueuePage />);
  expect(
    await screen.findByText("Why it stopped: The agent stopped answering"),
  ).toBeDefined();
});

it("says when a dispatch had no claims", async () => {
  mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": {
      ...RUN,
      status: "stopped",
      claims: [],
      summary: { ...RUN.summary, in_progress: [] },
    },
  });
  render(<QueuePage />);
  expect(
    await screen.findByText("No claims were waiting or in progress."),
  ).toBeDefined();
  expect(runPanel().getByText(/· Stopped ·/)).toBeDefined();
});

it("says when no dispatch has run yet", async () => {
  mockApi({
    "GET /api/claims": [{ ...ROW, status: "needs_handler" }],
    "GET /api/dispatches/latest": null,
  });
  render(<QueuePage />);
  expect(await screen.findByText("CLM-1001")).toBeDefined();
  expect(runPanel().getByText("No dispatch has run yet.")).toBeDefined();
  expect(table().getByText("Left for a handler")).toBeDefined();
  expect(
    cards().getByText("Left for a handler").previousSibling?.textContent,
  ).toBe("1");
});

it("says when the run cannot be read", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) =>
      Promise.resolve(
        input === "/api/dispatches/latest"
          ? new Response("{}", { status: 500 })
          : new Response(JSON.stringify([ROW])),
      ),
    ),
  );
  render(<QueuePage />);
  expect(
    await screen.findByText("The backend is not responding."),
  ).toBeDefined();
});

function startForm() {
  return within(screen.getByRole("form", { name: "Start a dispatch" }));
}

async function agentsInput() {
  await screen.findByRole("form", { name: "Start a dispatch" });
  const input = startForm().getByRole("spinbutton", {
    name: /Claim agents at once/,
  });
  await vi.waitFor(() => {
    expect((input as HTMLInputElement).value).not.toBe("");
  });
  return input as HTMLInputElement;
}

it("starts a dispatch with 3 claim agents by default, up to 25", async () => {
  const fetchMock = mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
    "POST /api/dispatches/start": { status: "accepted" },
  });
  render(<QueuePage />);
  const input = await agentsInput();
  expect(input.value).toBe("3");
  expect(input.min).toBe("1");
  expect(input.max).toBe("25");
  expect(startForm().getByText("(1 to 25)")).toBeDefined();
  fireEvent.change(input, { target: { value: "5" } });
  fireEvent.click(startForm().getByRole("button", { name: "Start dispatch" }));
  expect(await startForm().findByText("Dispatch started.")).toBeDefined();
  const start = fetchMock.mock.calls.find(
    ([path]) => path === "/api/dispatches/start",
  );
  expect(start?.[1]?.body).toBe(
    JSON.stringify({ concurrency: 5, max_claims: 5 }),
  );
});

it.each([
  ["2", 2, /at most, oldest first/],
  ["", null, /every claim will be worked/],
])("limits a dispatch's claims (%j)", async (typed, sent, hint) => {
  const fetchMock = mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
    "POST /api/dispatches/start": { status: "accepted" },
  });
  render(<QueuePage />);
  await agentsInput();
  const limit = startForm().getByRole("spinbutton", { name: /Claims to work/ });
  expect((limit as HTMLInputElement).value).toBe("5");
  fireEvent.change(limit, { target: { value: typed } });
  expect(startForm().getByText(hint)).toBeDefined();
  fireEvent.click(startForm().getByRole("button", { name: "Start dispatch" }));
  await startForm().findByText("Dispatch started.");
  const start = fetchMock.mock.calls.find(
    ([path]) => path === "/api/dispatches/start",
  );
  expect(start?.[1]?.body).toBe(
    JSON.stringify({ concurrency: 3, max_claims: sent }),
  );
});

it.each([
  [409, "A dispatch or evaluation is already running"],
  [503, "The agent's service is not running"],
])("shows why a start failed (%i)", async (status, detail) => {
  mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
  });
  const fetchMock = vi.mocked(fetch);
  const answer = fetchMock.getMockImplementation();
  fetchMock.mockImplementation((input, init) =>
    input === "/api/dispatches/start"
      ? Promise.resolve(new Response(JSON.stringify({ detail }), { status }))
      : (answer?.(input, init) ?? Promise.reject(new Error("no route"))),
  );
  render(<QueuePage />);
  await agentsInput();
  fireEvent.click(startForm().getByRole("button", { name: "Start dispatch" }));
  expect(await startForm().findByText(detail)).toBeDefined();
});
