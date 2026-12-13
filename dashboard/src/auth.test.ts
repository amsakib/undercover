import { createClient } from "@supabase/supabase-js";
import { expect, it, vi } from "vitest";
import { longAccessToken } from "./auth";

const auth = vi.hoisted(() => ({
  getSession: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock("@supabase/supabase-js", () => ({
  createClient: vi.fn(() => ({ auth })),
}));

function signedInFor(minutes: number) {
  const expires_at = Date.now() / 1000 + minutes * 60;
  const session = { access_token: "old", expires_at };
  auth.getSession.mockResolvedValue({ data: { session } });
  auth.refreshSession.mockReset().mockResolvedValue({
    data: { session: { access_token: "renewed" } },
    error: null,
  });
}

it("renews a sign-in with less than 20 minutes left", async () => {
  signedInFor(19);
  expect(await longAccessToken()).toBe("renewed");
  expect(createClient).toHaveBeenCalledTimes(1);
});

it("keeps one with more", async () => {
  signedInFor(21);
  expect(await longAccessToken()).toBe("old");
  expect(auth.refreshSession).not.toHaveBeenCalled();
});

it("says so when the sign-in can't be renewed", async () => {
  signedInFor(5);
  auth.refreshSession.mockResolvedValue({
    data: { session: null },
    error: new Error("Invalid refresh token"),
  });
  await expect(longAccessToken()).rejects.toThrow("Invalid refresh token");
});

it("has none to give with nobody signed in", async () => {
  auth.getSession.mockResolvedValue({ data: { session: null } });
  expect(await longAccessToken()).toBeNull();
});
