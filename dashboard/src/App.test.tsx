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
import { CLAIM, DANA, mockApi, POLICY, ROW } from "./testApi";

vi.mock("./auth", () => ({
  accessToken: vi.fn(() => Promise.resolve("token")),
  signIn: vi.fn(),
  signOut: vi.fn(() => Promise.resolve()),
  onSessionChange: vi.fn(),
}));

let changed: ((signedIn: boolean) => void) | undefined;

beforeEach(() => {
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

it("shows the sign-in page with no session", () => {
  mockApi(ROUTES);
  render(<App />);
  act(() => {
    changed?.(false);
  });
  expect(screen.getByRole("heading", { name: "Sign in" })).toBeDefined();
  expect(screen.queryByText("Claims queue")).toBeNull();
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

it("shows who is signed in, and signs out back to the sign-in page", async () => {
  mockApi(ROUTES);
  render(<App />);
  act(() => {
    changed?.(true);
  });
  expect(await screen.findByText("Claims queue")).toBeDefined();
  expect(screen.getByText("Dana Whitfield")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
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
  mockApi(ROUTES);
  render(<App />);
  act(() => {
    changed?.(true);
  });
  expect(await screen.findByText("Claims queue")).toBeDefined();
  act(() => {
    window.location.hash = "#/claims/CLM-1001";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(await screen.findByText("Back to the queue")).toBeDefined();
});

it("opens the Copilot the first time, and remembers the choice", async () => {
  mockApi(ROUTES);
  const signedIn = async () => {
    render(<App />);
    act(() => {
      changed?.(true);
    });
    await screen.findByText("Claims queue");
  };
  await signedIn();
  expect(screen.getByRole("complementary", { name: "Copilot" })).toBeDefined();
  expect(screen.queryByText("Senior Claims Handler")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Collapse the Copilot" }));
  cleanup();
  await signedIn();
  expect(screen.queryByRole("complementary")).toBeNull();
  expect(screen.getByText("Senior Claims Handler")).toBeDefined();
  const tab = screen.getByRole("button", { name: "Open the Copilot" });
  expect(tab.querySelector("svg")).not.toBeNull();
  fireEvent.click(tab);
  expect(screen.getByRole("complementary", { name: "Copilot" })).toBeDefined();
});
