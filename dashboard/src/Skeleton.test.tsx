import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ClaimPage } from "./ClaimPage";
import { ClaimsPage } from "./ClaimsPage";
import { EvaluationPage } from "./EvaluationPage";
import { ImprovementPage } from "./ImprovementPage";
import { PerformancePage } from "./PerformancePage";
import { SettingsPage } from "./SettingsPage";
import { CLAIM, heldBack, mockApi, ROW } from "./testApi";
import { VersionsPage } from "./VersionsPage";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function pass(milliseconds: number) {
  return act(() => vi.advanceTimersByTimeAsync(milliseconds));
}

/** What a screen reader hears the page say it's loading. Blocks that still wait to
 * show are hidden from it too. */
function loading() {
  return screen.queryAllByRole("status").map((status) => {
    const [label, blocks] = status.children;
    expect(blocks.getAttribute("aria-hidden")).toBe("true");
    expect(blocks.querySelector(".skeleton-line")).not.toBeNull();
    return label.textContent;
  });
}

it.each([
  ["Claims", <ClaimsPage />, ["Loading the claims"]],
  ["Performance", <PerformancePage />, ["Loading the evaluations"]],
  ["Evaluation 4", <EvaluationPage runId={4} />, ["Loading the evaluation"]],
  ["Agent", <ImprovementPage />, ["Loading the rounds"]],
  ["Agent", <VersionsPage />, ["Loading the versions"]],
  ["Settings", <SettingsPage />, ["Loading the settings"]],
  [
    "CLM-1001",
    <ClaimPage claimId="CLM-1001" />,
    ["Loading CLM-1001", "Loading the policy", "Loading the timeline"],
  ],
])(
  "shows the skeleton of %s once it has loaded for a moment",
  async (title, page, labels) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => heldBack().promise),
    );
    render(page);
    expect(
      screen.getByRole("heading", { level: 1, name: title }),
    ).toBeDefined();
    await pass(149);
    expect(loading()).toEqual([]);
    await pass(1);
    expect(loading()).toEqual(labels);
  },
);

it("shows no skeleton on a fast load or a refresh", async () => {
  const routes: Record<string, unknown> = {
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
  };
  mockApi(routes);
  render(<ClaimsPage />);
  await pass(100);
  expect(screen.getByText("Flight home canceled")).toBeDefined();
  expect(screen.queryByText("Loading the claims")).toBeNull();
  routes["GET /api/claims"] = heldBack().promise;
  await pass(4000);
  expect(screen.getByText("Flight home canceled")).toBeDefined();
  expect(loading()).toEqual([]);
});

it("keeps the policy's skeleton from the page's first moment until it arrives", async () => {
  mockApi({
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/claims/CLM-1001/steps": [],
    "GET /api/policies/POL-2001": heldBack().promise,
  });
  render(<ClaimPage claimId="CLM-1001" />);
  const policy = screen.getByText("Loading the policy");
  await pass(200);
  expect(screen.getByText("Hotel receipt")).toBeDefined();
  expect(screen.getByText("Loading the policy")).toBe(policy);
  expect(loading()).toEqual(["Loading the policy"]);
});
