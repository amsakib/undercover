import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim, Run } from "./api";
import { ClaimPage } from "./ClaimPage";
import { ClaimsPage } from "./ClaimsPage";
import { CLAIM, heldBack, mockApi, POLICY, ROW, RUN } from "./testApi";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const STOPPING: Run = {
  ...RUN,
  stopping: true,
  stop_reason: "Stopped by Dana Whitfield",
};
const STOPPED: Run = {
  ...RUN,
  status: "stopped",
  stop_reason: "Stopped by Dana Whitfield",
  claims: RUN.claims.map((claim) =>
    claim.status === "in_progress" ? { ...claim, status: "stopped" } : claim,
  ),
  summary: { ...RUN.summary, in_progress: [], stopped: ["CLM-1002"] },
};

/** The Claims page with a dispatch, the strip on it, and what the page reads next. */
async function dispatchPanel(run: Run, routes: Record<string, unknown> = {}) {
  const shown: Record<string, unknown> = {
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": run,
    ...routes,
  };
  const fetchMock = mockApi(shown);
  render(<ClaimsPage />);
  const panel = within(await screen.findByRole("region", { name: "Dispatch" }));
  return { fetchMock, panel, shown };
}

async function claimPage(claim: Claim, routes: Record<string, unknown> = {}) {
  const shown: Record<string, unknown> = {
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": [],
    "GET /api/policies/POL-2001": POLICY,
    ...routes,
  };
  const fetchMock = mockApi(shown);
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("heading", { name: "Timeline" });
  return { fetchMock, shown };
}

function posted(fetchMock: ReturnType<typeof mockApi>) {
  return fetchMock.mock.calls
    .filter(([, init]) => init?.method === "POST")
    .map(([path]) => path);
}

it("stops a running dispatch, and shows that it's stopping", async () => {
  const { fetchMock, panel, shown } = await dispatchPanel(RUN, {
    "POST /api/dispatches/1/stop": STOPPING,
  });
  shown["GET /api/dispatches/latest"] = STOPPING;
  fireEvent.click(panel.getByRole("button", { name: "Stop dispatch" }));
  const stopping = await panel.findByRole("button", { name: "Stopping" });
  expect((stopping as HTMLButtonElement).disabled).toBe(true);
  expect(
    panel.getByText(/^Stopped by Dana Whitfield\. Each claim/),
  ).toBeDefined();
  expect(panel.queryByText(/Why it stopped/)).toBeNull();
  expect(posted(fetchMock)).toEqual(["/api/dispatches/1/stop"]);
});

it("resumes a dispatch that ended with claims left", async () => {
  const { fetchMock, panel } = await dispatchPanel(STOPPED, {
    "POST /api/dispatches/1/resume": { status: "accepted" },
  });
  expect(
    panel.getByText("Why it stopped: Stopped by Dana Whitfield"),
  ).toBeDefined();
  fireEvent.click(
    panel.getByRole("button", { name: "Resume dispatch (2 claims left)" }),
  );
  await waitFor(() => {
    expect(posted(fetchMock)).toEqual(["/api/dispatches/1/resume"]);
  });
});

it("offers no resume for a dispatch with nothing left", async () => {
  const { panel } = await dispatchPanel({
    ...RUN,
    status: "finished",
    unfinished: [],
  });
  expect(panel.queryByRole("button", { name: /Resume dispatch/ })).toBeNull();
  expect(panel.queryByRole("button", { name: "Stop dispatch" })).toBeNull();
});

it("says why a resume was refused beside the button", async () => {
  const { fetchMock, panel } = await dispatchPanel({
    ...STOPPED,
    unfinished: ["CLM-1002"],
  });
  fetchMock.mockImplementationOnce(() =>
    Promise.resolve(
      new Response(JSON.stringify({ detail: "An evaluation is running" }), {
        status: 409,
      }),
    ),
  );
  const resume = panel.getByRole("button", {
    name: "Resume dispatch (1 claim left)",
  });
  fireEvent.click(resume);
  expect(await panel.findByText("An evaluation is running")).toBeDefined();
  expect((resume as HTMLButtonElement).disabled).toBe(false);
});

it("stops or resumes a claim on its row", async () => {
  const { fetchMock } = await dispatchPanel(STOPPED, {
    "GET /api/claims": [
      { ...ROW, claim_id: "CLM-1001", status: "decided" },
      { ...ROW, claim_id: "CLM-1002", status: "in_progress" },
      { ...ROW, claim_id: "CLM-1003", status: "in_progress", stopping: true },
      { ...ROW, claim_id: "CLM-1004", status: "stopped" },
    ],
    "POST /api/claims/CLM-1002/stop": CLAIM,
    "POST /api/claims/CLM-1004/resume": CLAIM,
  });
  const row = (name: RegExp) => within(screen.getByRole("row", { name }));
  fireEvent.click(row(/CLM-1002/).getByRole("button", { name: "Stop" }));
  fireEvent.click(row(/CLM-1004/).getByRole("button", { name: "Resume" }));
  expect(row(/CLM-1001/).queryByRole("button")).toBeNull();
  expect(
    row(/CLM-1003/).getByRole<HTMLButtonElement>("button", {
      name: "Stopping",
    }).disabled,
  ).toBe(true);
  await waitFor(() => {
    expect(posted(fetchMock)).toEqual([
      "/api/claims/CLM-1002/stop",
      "/api/claims/CLM-1004/resume",
    ]);
  });
});

it("keeps saying Stopping until the page has the claim's new status", async () => {
  const working: Claim = { ...CLAIM, status: "in_progress" };
  const next = heldBack<Claim>();
  const { shown } = await claimPage(working, {
    "POST /api/claims/CLM-1001/stop": working,
  });
  const button = screen.getByRole("button", { name: "Stop" });
  shown["GET /api/claims/CLM-1001"] = next.promise;
  const labels = new Set<string | null>();
  const seen = new MutationObserver(() => labels.add(button.textContent));
  seen.observe(button, { childList: true, subtree: true, characterData: true });
  fireEvent.click(button);
  await act(() => new Promise((done) => setTimeout(done, 50)));
  next.resolve({ ...working, stopping: true });
  await act(() => new Promise((done) => setTimeout(done, 50)));
  seen.disconnect();
  expect([...labels]).toEqual(["Stopping"]);
});

it("keeps a resume's button until it's answered, and then says why it was refused", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const answer = heldBack();
  const { panel, shown } = await dispatchPanel(STOPPED, {
    "POST /api/dispatches/1/resume": answer.promise,
  });
  fireEvent.click(panel.getByRole("button", { name: /^Resume dispatch/ }));
  shown["GET /api/dispatches/latest"] = RUN;
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(panel.getByText("Current dispatch")).toBeDefined();
  expect(panel.getByRole("button", { name: "Resuming" })).toBeDefined();
  expect(panel.queryByRole("button", { name: "Stop dispatch" })).toBeNull();
  shown["GET /api/dispatches/latest"] = STOPPED;
  await act(() => vi.advanceTimersByTimeAsync(2000));
  answer.reject(new Error("The agent's service is not running"));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(panel.getByText("The agent's service is not running")).toBeDefined();
  expect(
    panel.getByRole("button", { name: /^Resume dispatch/ }),
  ).toHaveProperty("disabled", false);
});

it("ignores a read that the answer to a stop has overtaken", async () => {
  const late = heldBack<Claim[]>();
  const { shown } = await dispatchPanel(RUN, {
    "GET /api/claims": [{ ...ROW, status: "in_progress" }],
    "POST /api/claims/CLM-1001/stop": CLAIM,
  });
  vi.useFakeTimers();
  cleanup();
  render(<ClaimsPage />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  shown["GET /api/claims"] = late.promise;
  await act(() => vi.advanceTimersByTimeAsync(2000));
  shown["GET /api/claims"] = [{ ...ROW, status: "stopped" }];
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("button", { name: "Resume" })).toBeDefined();
  late.resolve([{ ...CLAIM, status: "in_progress" }]);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("button", { name: "Resume" })).toBeDefined();
});

it("stops a claim on its page", async () => {
  const working: Claim = { ...CLAIM, status: "in_progress" };
  const { shown } = await claimPage(working, {
    "POST /api/claims/CLM-1001/stop": working,
  });
  expect(screen.getByText("Working")).toBeDefined();
  shown["GET /api/claims/CLM-1001"] = { ...working, stopping: true };
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  expect(await screen.findByRole("button", { name: "Stopping" })).toBeDefined();
});

it("resumes a stopped claim on its page, which shows who stopped it", async () => {
  const stopped: Claim = { ...CLAIM, status: "stopped" };
  const { shown } = await claimPage(stopped, {
    "GET /api/claims/CLM-1001/steps": [
      {
        step_id: 1,
        kind: "stopped",
        text: "Stopped by Dana Whitfield",
        detail: null,
        at: "2026-12-14T10:00:00+00:00",
      },
    ],
    "POST /api/claims/CLM-1001/resume": stopped,
  });
  expect(await screen.findByText("Stopped by Dana Whitfield")).toBeDefined();
  expect(screen.queryByText("Working")).toBeNull();
  expect(screen.getByText(/with its progress kept/)).toBeDefined();
  shown["GET /api/claims/CLM-1001"] = { ...CLAIM, status: "in_progress" };
  fireEvent.click(screen.getByRole("button", { name: "Resume" }));
  expect(await screen.findByText("Working")).toBeDefined();
});

it("offers no stop for an evaluation's copy", async () => {
  await claimPage({ ...CLAIM, status: "in_progress", evaluation_id: 4 });
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
});
