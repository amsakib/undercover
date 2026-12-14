import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Configuration, VersionDetail, VersionRow } from "./api";
import { VersionsPage } from "./VersionsPage";
import { heldBack, mockApi, playScrolling } from "./testApi";

let scrolled: ReturnType<typeof playScrolling>;

beforeEach(() => {
  scrolled = playScrolling();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const V1: VersionRow = {
  version: 1,
  instructions: "# UnderCover Agent\n\nDecide claims.",
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  reason: "The claim agent as it was before the improver",
  proposed_by: "UnderCover",
  approved_by: null,
  approved_by_name: null,
  approved_at: null,
  created_at: "2026-12-05T10:00:00+00:00",
  round_id: null,
  status: "kept",
  scores: {
    evaluation: { runs: 0, measures: null },
    held_out: {
      runs: 2,
      measures: {
        decision_accuracy: 0.8,
        accuracy: 0.76,
        cost_of_mistakes: 100,
        straight_through: 0.9,
        cost_per_claim: 0.0031,
        seconds_per_claim: 14,
        run_seconds: 40,
        grade: 1.85,
        judge_cost: 0.01,
      },
    },
  },
};

const V2: VersionRow = {
  ...V1,
  version: 2,
  instructions:
    "# UnderCover Agent\n\nDecide claims.\nRefer a claim over $5,000.",
  reason: "Approvals the handlers referred",
  proposed_by: "UnderCover Improver",
  approved_by: "HND-01",
  approved_by_name: "Dana Whitfield",
  approved_at: "2026-12-05T11:00:00+00:00",
  round_id: 1,
  status: "current",
  scores: {
    evaluation: { runs: 0, measures: null },
    held_out: { runs: 0, measures: null },
  },
};

const CONFIGURATION: Configuration = { current: 2, versions: [V2, V1] };

const DETAIL: VersionDetail = {
  ...V2,
  before: { model: "openai/gpt-6-luna", reasoning_effort: "low" },
  diff: [
    { kind: "folded", text: "2 unchanged lines" },
    { kind: "same", text: "Decide claims." },
    { kind: "removed", text: "Old rule." },
    { kind: "added", text: "Refer a claim over $5,000." },
  ],
};

it("shows the current version and every version with its scores", async () => {
  mockApi({ "GET /api/configuration": CONFIGURATION });
  render(<VersionsPage />);
  expect(
    await screen.findByText("Version 2, the current version"),
  ).toBeDefined();
  expect(
    screen.getByRole("heading", { level: 1, name: "Agent" }),
  ).toBeDefined();
  const open = screen
    .getByText(/Refer a claim over \$5,000\./)
    .closest("details");
  expect(open?.open).toBe(false);
  expect(
    within(open ?? document.body).getByRole("heading", {
      name: "UnderCover Agent",
    }),
  ).toBeDefined();
  const rows = within(
    screen.getByRole("table", { name: "Versions" }),
  ).getAllByRole("row");
  expect(rows[1].textContent).toContain("Current");
  expect(rows[1].textContent).toContain("Dana Whitfield");
  expect(rows[1].textContent).toContain("No held-out runs from a round yet");
  expect(rows[2].textContent).toContain("76%");
  expect(rows[2].textContent).toContain("1.85 of 3");
  expect(rows[2].textContent).toContain("under $0.01");
  expect(rows[2].textContent).toContain("Kept");
});

it("shows what a version changed, with additions and removals marked", async () => {
  mockApi({
    "GET /api/configuration": CONFIGURATION,
    "GET /api/configuration/versions/2": DETAIL,
  });
  render(<VersionsPage />);
  const rows = within(
    await screen.findByRole("table", { name: "Versions" }),
  ).getAllByRole("row");
  fireEvent.click(
    within(rows[1]).getByRole("button", { name: "Show changes" }),
  );
  expect(await screen.findByText("What version 2 changed")).toBeDefined();
  const diff = screen.getByRole("list", {
    name: "Changes to the instructions",
  });
  expect(
    within(diff).getByLabelText("Added: Refer a claim over $5,000.")
      .textContent,
  ).toContain("+");
  expect(
    within(diff).getByLabelText("Removed: Old rule.").textContent,
  ).toContain("-");
  expect(screen.getByText(/1 line added, 1 removed/)).toBeDefined();
});

it("says a version is loading on its button, then scrolls to it", async () => {
  const detail = heldBack<VersionDetail>();
  mockApi({
    "GET /api/configuration": CONFIGURATION,
    "GET /api/configuration/versions/2": detail.promise,
  });
  render(<VersionsPage />);
  const [second, first] = await screen.findAllByRole<HTMLButtonElement>(
    "button",
    { name: "Show changes" },
  );
  fireEvent.click(second);
  expect(second.textContent).toBe("Loading");
  expect(first.disabled).toBe(true);
  expect(scrolled).not.toHaveBeenCalled();
  detail.resolve(DETAIL);
  expect(await screen.findByText("What version 2 changed")).toBeDefined();
  expect(scrolled).toHaveBeenCalledOnce();
  expect(second.textContent).toBe("Show changes");
});

it("says beside the button when a version doesn't load", async () => {
  mockApi({ "GET /api/configuration": CONFIGURATION });
  render(<VersionsPage />);
  const [second] = await screen.findAllByRole<HTMLButtonElement>("button", {
    name: "Show changes",
  });
  fireEvent.click(second);
  const alert = await within(second.closest("td") ?? document.body).findByRole(
    "alert",
  );
  expect(alert.textContent).toBe("It didn't load. Try again.");
  expect(second.disabled).toBe(false);
});

it("says version 1 is the agent as it was", async () => {
  mockApi({
    "GET /api/configuration": CONFIGURATION,
    "GET /api/configuration/versions/1": { ...V1, before: null, diff: [] },
  });
  render(<VersionsPage />);
  const rows = within(
    await screen.findByRole("table", { name: "Versions" }),
  ).getAllByRole("row");
  fireEvent.click(
    within(rows[2]).getByRole("button", { name: "Show changes" }),
  );
  expect(
    await screen.findByText(/as it was before the improver\./),
  ).toBeDefined();
});

it("says what to do when the configuration doesn't load", async () => {
  mockApi({});
  render(<VersionsPage />);
  expect(
    await screen.findByText(/didn't load. Check that the backend/),
  ).toBeDefined();
});
