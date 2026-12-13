import { act, cleanup, render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RoundStage, RunStatus, Status, VersionStatus } from "./api";
import { App } from "./App";
import * as auth from "./auth";
import { ClaimPage } from "./ClaimPage";
import { VersionsPage } from "./VersionsPage";
import { EvaluationPage } from "./EvaluationPage";
import { ImprovementPage } from "./ImprovementPage";
import { ClaimsPage } from "./ClaimsPage";
import { PerformancePage } from "./PerformancePage";
import { SettingsPage } from "./SettingsPage";
import {
  ClaimBadge,
  DecisionBadge,
  RoundBadge,
  RunBadge,
  VersionBadge,
} from "./StatusBadge";
import {
  CLAIM,
  DANA,
  mockApi,
  POLICY,
  renderAs,
  ROW,
  windowWidth,
} from "./testApi";

vi.mock("./auth", () => ({
  accessToken: vi.fn(() => Promise.resolve("token")),
  signIn: vi.fn(),
  signOut: vi.fn(() => Promise.resolve()),
  onSessionChange: vi.fn(),
}));

let changed: ((signedIn: boolean) => void) | undefined;

beforeEach(() => {
  windowWidth(1440);
  vi.mocked(auth.onSessionChange).mockImplementation((callback) => {
    changed = callback;
    return () => undefined;
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const PAGES: [string, ReactElement][] = [
  ["Claims", <ClaimsPage key="claims" />],
  ["CLM-1001", <ClaimPage key="claim" claimId="CLM-1001" />],
  ["Performance", <PerformancePage key="performance" />],
  ["Evaluation 8", <EvaluationPage key="evaluation" runId={8} />],
  ["Agent", <ImprovementPage key="improvement" />],
  ["Agent", <VersionsPage key="versions" />],
  ["Settings", <SettingsPage key="settings" />],
];

it.each(PAGES)(
  "%s has one page header saying what it is for",
  (title, page) => {
    mockApi({});
    const { container } = renderAs(DANA, page);
    const headers = container.querySelectorAll("header.page-header");
    expect(headers).toHaveLength(1);
    expect(headers[0].querySelector("h1")?.textContent).toBe(title);
    expect(headers[0].querySelector("p")?.textContent).not.toBe("");
  },
);

it.each([
  ["#/", "Claims"],
  ["#/claims/CLM-1001", "Claims"],
  ["#/performance", "Performance"],
  ["#/performance/8", "Performance"],
  ["#/agent/improvement", "Agent"],
  ["#/agent/versions", "Agent"],
  ["#/settings", undefined],
])("the navigation marks %s as %s", async (hash, name) => {
  window.location.hash = hash;
  mockApi({
    "GET /api/me": DANA,
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
    "GET /api/claims/CLM-1001": CLAIM,
    "GET /api/policies/POL-2001": POLICY,
    "GET /api/claims/CLM-1001/steps": [],
  });
  render(<App />);
  act(() => {
    changed?.(true);
  });
  const nav = await screen.findByRole("navigation", { name: "Pages" });
  const marked = [...nav.querySelectorAll('[aria-current="page"]')];
  expect(marked.map((page) => page.textContent)).toEqual(name ? [name] : []);
});

function badgeOf(element: ReactElement): [string, string] {
  const { container } = render(element);
  const badge = container.firstElementChild;
  const found: [string, string] = [
    badge?.className ?? "",
    badge?.textContent ?? "",
  ];
  cleanup();
  return found;
}

it("shows every status with a color and a word", () => {
  const badges: ReactElement[] = [];
  const claims: Status[] = [
    "waiting",
    "in_progress",
    "awaiting_signoff",
    "sent_back",
    "stopped",
    "decided",
    "needs_handler",
  ];
  for (const status of claims) badges.push(<ClaimBadge status={status} />);
  for (const decision of ["approve", "decline", "refer"] as const)
    badges.push(<DecisionBadge decision={decision} />);
  const runs: RunStatus[] = ["running", "finished", "stopped"];
  for (const status of runs) badges.push(<RunBadge status={status} />);
  const versions: VersionStatus[] = ["current", "kept", "rolled_back", "tried"];
  for (const status of versions) badges.push(<VersionBadge status={status} />);
  const stages: RoundStage[] = [
    "first_evaluations",
    "improver_working",
    "awaiting_change",
    "evaluating",
    "verdict",
    "awaiting_recipe",
    "finished",
    "stopped",
  ];
  for (const stage of stages)
    for (const verdict of ["kept", "rolled_back", null] as const)
      badges.push(<RoundBadge round={{ stage, verdict }} />);
  for (const element of badges) {
    const [className, word] = badgeOf(element);
    expect(className).toMatch(/\btone-(blue|amber|green|red|grey)\b/);
    expect(word.trim()).not.toBe("");
  }
});

it("right-aligns money in tables, with its unit", async () => {
  mockApi({
    "GET /api/claims": [ROW],
    "GET /api/dispatches/latest": null,
  });
  renderAs(DANA, <ClaimsPage />);
  const table = await screen.findByRole("table", { name: "Claims" });
  const cells = [...table.querySelectorAll("td")].filter((td) =>
    /[$%]/.test(td.textContent),
  );
  expect(cells.length).toBeGreaterThan(0);
  for (const cell of cells) {
    expect(cell.className).toContain("num");
    expect(cell.textContent).toMatch(/^\$[\d,]+\.\d{2}$|^\d+%$/);
  }
});
