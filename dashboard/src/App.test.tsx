import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import * as auth from "./auth";
import {
  CLAIM,
  DANA,
  heldBack,
  mockApi,
  POLICY,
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
  vi.clearAllMocks();
  window.location.hash = "";
  localStorage.clear();
});

const ROUTES = {
  "GET /api/me": DANA,
  "GET /api/claims": [ROW],
  "GET /api/dispatches/latest": null,
  "GET /api/claims/CLM-1001": CLAIM,
  "GET /api/policies/POL-2001": POLICY,
  "GET /api/claims/CLM-1001/steps": [],
};

/** The dashboard with Dana signed in. */
async function signedIn() {
  mockApi(ROUTES);
  render(<App />);
  act(() => {
    changed?.(true);
  });
  await screen.findByRole("heading", { level: 1, name: "Claims" });
}

function menu() {
  return screen.getByRole("button", { name: "Menu for Dana Whitfield" });
}

it("shows the sign-in page with no session", () => {
  mockApi(ROUTES);
  render(<App />);
  act(() => {
    changed?.(false);
  });
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeDefined();
  expect(screen.queryByRole("navigation")).toBeNull();
});

it("shows the header's bar until it knows who is signed in", async () => {
  mockApi(ROUTES);
  render(<App />);
  const checking = await screen.findByRole("status");
  expect(checking.textContent).toBe("Checking who is signed in");
  expect(checking.querySelector(".topbar")).not.toBeNull();
});

it("says what to do when the sign-in fails", async () => {
  mockApi(ROUTES);
  vi.mocked(auth.signIn).mockRejectedValue(new Error("Invalid login"));
  render(<App />);
  act(() => {
    changed?.(false);
  });
  fireEvent.change(screen.getByLabelText("Email"), {
    target: { value: "dana.whitfield@undercover.example" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "wrong" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /didn't match. Check them and try again/,
  );
  expect(auth.signIn).toHaveBeenCalledWith(
    "dana.whitfield@undercover.example",
    "wrong",
  );
});

it("says it's signing in until the sign-in is known", async () => {
  mockApi({ ...ROUTES, "GET /api/me": undefined });
  const answer = heldBack<undefined>();
  vi.mocked(auth.signIn).mockReturnValue(answer.promise);
  render(<App />);
  act(() => {
    changed?.(false);
  });
  fireEvent.submit(screen.getByRole("button", { name: "Sign in" }));
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Signing in" })
      .disabled,
  ).toBe(true);
  act(() => {
    changed?.(true);
  });
  expect(screen.queryByRole("button", { name: "Sign in" })).toBeNull();
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /aren't set up as a claims handler/,
  );
});

it("shows who is signed in, and signs out back to the sign-in page", async () => {
  await signedIn();
  expect(screen.getByText("Dana Whitfield")).toBeDefined();
  fireEvent.click(menu());
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(screen.getByRole("button", { name: "Signing out" })).toBeDefined();
  expect(auth.signOut).toHaveBeenCalled();
  act(() => {
    changed?.(false);
  });
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeDefined();
});

it("signs out someone who isn't a handler, saying why", async () => {
  mockApi({ ...ROUTES, "GET /api/me": undefined });
  render(<App />);
  act(() => {
    changed?.(true);
  });
  expect((await screen.findByRole("alert")).textContent).toMatch(
    /aren't set up as a claims handler/,
  );
  expect(auth.signOut).toHaveBeenCalled();
});

it("switches between the queue and a claim by the URL", async () => {
  await signedIn();
  act(() => {
    window.location.hash = "#/claims/CLM-1001";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(await screen.findByText("Back to claims")).toBeDefined();
});

it.each([
  [1440, true],
  [1201, true],
  [1200, false],
  [390, false],
])("at %d pixels, the Copilot starts open: %s", async (pixels, open) => {
  windowWidth(pixels);
  await signedIn();
  expect(screen.queryAllByRole("complementary")).toHaveLength(open ? 1 : 0);
  const button = screen.getByRole("button", { name: "Copilot" });
  expect(button.getAttribute("aria-expanded")).toBe(String(open));
});

it("remembers whether the Copilot is open, however wide the window", async () => {
  await signedIn();
  fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
  expect(screen.queryByRole("complementary")).toBeNull();
  cleanup();
  await signedIn();
  expect(screen.queryByRole("complementary")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
  cleanup();
  windowWidth(1100);
  await signedIn();
  expect(screen.getByRole("complementary", { name: "Copilot" })).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Close the Copilot" }));
  expect(screen.queryByRole("complementary")).toBeNull();
});

it("opens the menu, and closes it on Escape or a click elsewhere", async () => {
  await signedIn();
  expect(screen.queryByText("Senior Claims Handler")).toBeNull();
  fireEvent.click(menu());
  expect(screen.getByText("Senior Claims Handler")).toBeDefined();
  expect(
    screen.getByRole("link", { name: "Settings" }).getAttribute("href"),
  ).toBe("#/settings");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByText("Senior Claims Handler")).toBeNull();
  expect(document.activeElement).toBe(menu());

  fireEvent.click(menu());
  fireEvent.pointerDown(screen.getByText("Senior Claims Handler"));
  expect(screen.getByText("Senior Claims Handler")).toBeDefined();
  fireEvent.pointerDown(screen.getByRole("main"));
  expect(screen.queryByText("Senior Claims Handler")).toBeNull();
});
