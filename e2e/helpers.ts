import {
  test as base,
  expect,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

export const AGENT = "http://127.0.0.1:8003";
export const AUTH = "http://127.0.0.1:8004";
export const PASSWORD = "e2e-handler-password";
export const DANA = "dana.whitfield@undercover.example";
export const MARCUS = "marcus.oyelaran@undercover.example";
export const AGENT_KEY = "e2e-agent-key-of-at-least-32-characters";

/** Playwright's test, with `agent`: requests that play the agent's side, sending
 * its key. */
export const test = base.extend<{ agent: APIRequestContext }>({
  agent: async ({ playwright, baseURL }, use) => {
    const agent = await playwright.request.newContext({
      baseURL,
      extraHTTPHeaders: { "X-API-Key": AGENT_KEY },
    });
    await use(agent);
    await agent.dispose();
  },
});

export async function signIn(page: Page, email = DANA, path = "/") {
  await page.goto(path);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

export function queue(page: Page) {
  return page.getByRole("table", { name: "Claims queue" });
}

export async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  await request.post(`/api/claims/${claimId}/start`, {
    data: { thread_id: `${claimId}-e2e` },
  });
  await request.post(`/api/claims/${claimId}/steps`, {
    data: { kind: "message", text: `Working on ${claimId}.` },
  });
  const response = await request.post(`/api/claims/${claimId}/decision`, {
    data: {
      decision,
      payout,
      reasons: `Reasons for ${claimId}.`,
      policy_section: "Section 5. Baggage and Personal Effects",
    },
  });
  expect(response.ok()).toBe(true);
}
