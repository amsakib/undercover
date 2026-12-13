import {
  test as base,
  expect,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

const AGENT = "http://127.0.0.1:8003";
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

/** The payloads the backend has sent the agent's stand-in, in order. */
export async function payloads(request: APIRequestContext) {
  const response = await request.get(`${AGENT}/payloads`);
  return (await response.json()) as Record<string, string | number>[];
}

/** Act on the page, which starts some work at a path, and return what the backend
 * then asked of the agent's stand-in. */
export async function askedFor(
  page: Page,
  path: string,
  act: () => Promise<void>,
) {
  const answered = page.waitForResponse((r) => r.url().endsWith(path));
  await act();
  expect((await answered).status()).toBe(202);
  const sent = await payloads(page.request);
  return sent[sent.length - 1];
}

/** The menu under the handler's name. */
export function menu(page: Page) {
  return page.getByRole("button", { name: /^Menu for/ });
}

export async function signIn(page: Page, email = DANA, path = "/") {
  await page.goto(path);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(menu(page)).toBeVisible();
}

/** Check that no table is cut off at 1440 pixels with the Copilot open, or at 1280
 * with it closed. */
export async function expectWholeTables(page: Page) {
  const copilot = page.getByRole("button", { name: "Copilot", exact: true });
  const bar = page.getByRole("complementary", { name: "Copilot" });
  for (const [width, open] of [
    [1440, 1],
    [1280, 0],
  ]) {
    await page.setViewportSize({ width, height: 900 });
    if ((await bar.count()) !== open) await copilot.click();
    await expect(bar).toHaveCount(open);
    const hidden = await page
      .getByRole("main")
      .locator(".table-wrap")
      .evaluateAll((wraps) =>
        wraps.map((wrap) => wrap.scrollWidth - wrap.clientWidth),
      );
    expect(hidden.length).toBeGreaterThan(0);
    expect(Math.max(...hidden)).toBeLessThanOrEqual(0);
  }
}

export function queue(page: Page) {
  return page.getByRole("table", { name: "Claims", exact: true });
}

/** A claim's row on the Claims page. */
export function claimRow(page: Page, claimId: string) {
  return queue(page).getByRole("row", { name: new RegExp(claimId) });
}

/** Open the dialog that starts some work, and return it. */
export async function openDialog(page: Page, button: string) {
  await page.getByRole("button", { name: button }).click();
  return page.getByRole("dialog");
}

function hospitalBill(amount: number) {
  const line = {
    description: "Hospital bill",
    amount,
    quantity: 1,
    kind: "expense",
    nights: 0,
    hours: 0,
  };
  return { benefit: "emergency_medical", lines: [line], paid_by_others: 0 };
}

/** Put on file a calculation that gives the payout: one hospital bill for the
 * payout plus the deductible, read from a first calculation. */
async function calculate(
  request: APIRequestContext,
  claimId: string,
  payout: number,
) {
  const url = `/api/claims/${claimId}/payout`;
  const first = await request.post(url, { data: hospitalBill(payout) });
  const found = (await first.json()) as { payout: number };
  const bill = hospitalBill(
    Math.round((2 * payout - found.payout) * 100) / 100,
  );
  const second = await request.post(url, { data: bill });
  expect(((await second.json()) as { payout: number }).payout).toBe(payout);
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
    data: { kind: "message", text: `Working on ${claimId}.`, detail: null },
  });
  if (decision === "approve") await calculate(request, claimId, payout);
  const response = await request.post(`/api/claims/${claimId}/decision`, {
    data: {
      decision,
      payout,
      section: "Section 5. Baggage and Personal Effects",
      reason: `Reasons for ${claimId}.`,
      decided_by: "UnderCover Agent, version 1",
    },
  });
  expect(response.ok()).toBe(true);
}
