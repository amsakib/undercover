import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { SettingsRecord } from "./api";
import { SettingsPage } from "./SettingsPage";
import { DANA, heldBack, MARCUS, mockApi, renderAs } from "./testApi";
import { followAppearance } from "./theme";
import { UserMenu } from "./UserMenu";

vi.mock("./auth", () => ({
  accessToken: vi.fn(() => Promise.resolve("token")),
  signOut: vi.fn(),
}));

const listeners: (() => void)[] = [];
let prefersDark = false;

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn(function (
    this: HTMLDialogElement,
  ) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.open = false;
  });
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return prefersDark;
    },
    addEventListener: (_: string, listener: () => void) =>
      listeners.push(listener),
    removeEventListener: vi.fn(),
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  listeners.length = 0;
  prefersDark = false;
});

const SETTINGS = {
  approval_limit: 1000,
  objectives: { accuracy: 0.6, grade: 1 },
  noise: {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 0.15,
    seconds_per_claim: 0.15,
  },
  tolerance: {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 1,
    seconds_per_claim: 0.25,
  },
  spending_limit: 0.5,
  agents_at_once: 25,
};

const RECORD: SettingsRecord = {
  settings: SETTINGS,
  models_allowed: [
    {
      model: "openai/gpt-6-luna",
      reasoning_efforts: ["none", "low", "medium"],
      input_price: 0.1,
      output_price: 0.5,
    },
  ],
  changes: [
    {
      changed_by: "HND-01",
      changed_by_name: "Dana Whitfield",
      changed_at: "2026-12-05T10:00:00+00:00",
      before: { ...SETTINGS, spending_limit: 0.4 },
      after: SETTINGS,
    },
  ],
};

it("shows every setting, the models allowed and the changes", async () => {
  mockApi({ "GET /api/settings": RECORD });
  renderAs(DANA, <SettingsPage />);
  expect(await screen.findByLabelText("Approval limit")).toBeDefined();
  expect(screen.getByLabelText("Spending limit for each round")).toHaveProperty(
    "value",
    "0.5",
  );
  expect(screen.getByLabelText("Claim agents at once")).toHaveProperty(
    "value",
    "25",
  );
  expect(screen.getAllByLabelText("Time per claim")).toHaveLength(2);
  const models = screen.getByRole("table", { name: "Models allowed" });
  expect(models.textContent).toContain("none, low, medium");
  expect(models.textContent).toContain("$0.10");
  expect(models.textContent).toContain("$0.50");
  const changes = screen.getByRole("list", { name: "Changes" });
  expect(changes.textContent).toContain("Dana Whitfield");
  expect(changes.textContent).toContain("changed the spending limit");
});

it("shows Marcus the settings read only, and why", async () => {
  mockApi({ "GET /api/settings": RECORD });
  renderAs(MARCUS, <SettingsPage />);
  const limit = await screen.findByLabelText("Approval limit");
  expect((limit as HTMLInputElement).disabled).toBe(true);
  expect(
    screen.getByText(/sign off payouts over the limit can do this/),
  ).toBeDefined();
  expect(screen.queryByRole("button", { name: "Save settings" })).toBeNull();
});

it("asks Dana to confirm before it saves", async () => {
  const saved = { ...RECORD, settings: { ...SETTINGS, spending_limit: 0.75 } };
  const fetchMock = mockApi({
    "GET /api/settings": RECORD,
    "POST /api/settings": saved,
  });
  renderAs(DANA, <SettingsPage />);
  fireEvent.change(
    await screen.findByLabelText("Spending limit for each round"),
    {
      target: { value: "0.75" },
    },
  );
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  const dialog = screen.getByRole("dialog", { name: "Save the settings?" });
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(
    false,
  );
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Save settings" }),
  );
  await vi.waitFor(() => {
    const post = fetchMock.mock.calls.find(
      ([, init]) => init?.method === "POST",
    );
    expect(JSON.parse(post?.[1]?.body as string)).toEqual({
      ...SETTINGS,
      spending_limit: 0.75,
    });
  });
});

it("says it's saving, then Saved until a setting is changed", async () => {
  const saved = { ...RECORD, settings: { ...SETTINGS, approval_limit: 900 } };
  const answer = heldBack<SettingsRecord>();
  mockApi({
    "GET /api/settings": RECORD,
    "POST /api/settings": answer.promise,
  });
  renderAs(DANA, <SettingsPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Save settings" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.click(dialog.getByRole("button", { name: "Save settings" }));
  expect(dialog.getByRole("button", { name: "Saving" })).toBeDefined();
  answer.resolve(saved);
  expect(await screen.findByText("Saved")).toBeDefined();
  expect(screen.queryByRole("dialog")).toBeNull();
  const limit = screen.getByLabelText("Approval limit");
  expect(limit).toHaveProperty("value", "900");
  fireEvent.change(limit, { target: { value: "800" } });
  expect(screen.queryByText("Saved")).toBeNull();
});

it("says the settings weren't saved when the backend refuses", async () => {
  mockApi({ "GET /api/settings": RECORD });
  renderAs(DANA, <SettingsPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Save settings" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Save settings" }),
  );
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /weren't saved/,
  );
});

it("switches the appearance, remembers it, and follows the computer", () => {
  followAppearance();
  render(<UserMenu handler={DANA} />);
  fireEvent.click(screen.getByRole("button", { name: /Menu for/ }));
  expect(document.documentElement.dataset.theme).toBe("light");
  fireEvent.click(screen.getByLabelText("Dark"));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem("undercover-appearance")).toBe("dark");
  fireEvent.click(screen.getByLabelText("Same as the computer"));
  expect(document.documentElement.dataset.theme).toBe("light");
  prefersDark = true;
  act(() => {
    for (const listener of listeners) listener();
  });
  expect(document.documentElement.dataset.theme).toBe("dark");
});
