import { queue } from "./queue";
import { expect, test, type APIRequestContext } from "@playwright/test";

const AGENT = "http://127.0.0.1:8003";

async function decide(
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

test("the queue lists every claim in order", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Claims queue" }),
  ).toBeVisible();
  const rows = queue(page).getByRole("row");
  await expect(rows).toHaveCount(26);
  await expect(rows.nth(1)).toContainText("CLM-1001");
  await expect(rows.nth(1)).toContainText("Maya Patel");
  await expect(
    page.getByRole("list", { name: "Claims by status" }),
  ).toContainText("25Claims");
});

test("a decided claim shows the decision, reasons and steps", async ({
  page,
  request,
}) => {
  await decide(request, "CLM-1003", "decline", 0);
  await page.goto("/");
  const row = queue(page).getByRole("row", { name: /CLM-1003/ });
  await expect(row).toContainText("Decided");
  await expect(row).toContainText("Declined");
  await queue(page).getByRole("link", { name: "CLM-1003" }).click();
  await expect(page.getByText("Reasons for CLM-1003.")).toBeVisible();
  await expect(page.getByText("Declined", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Policy wording: Section 5. Baggage and Personal Effects"),
  ).toBeVisible();
  await expect(page.getByText("Working on CLM-1003.")).toBeVisible();
  await page.goBack();
  await expect(
    page.getByRole("heading", { name: "Claims queue" }),
  ).toBeVisible();
});

test("a sign-off on the dashboard reaches the agent's service", async ({
  page,
  request,
}) => {
  await decide(request, "CLM-1004", "approve", 1250);
  const early = await request.post("/api/claims/CLM-1004/payments", {
    data: { amount: 1250 },
  });
  expect(early.status()).toBe(409);

  await page.goto("/#/claims/CLM-1004");
  await expect(page.getByText("Waiting for sign-off")).toBeVisible();
  await expect(page.getByText("Not paid yet")).toBeVisible();
  await page.getByRole("combobox", { name: "Handler" }).selectOption("HND-03");
  await page.getByRole("button", { name: "Sign off $1,250.00" }).click();
  await expect(page.getByText(/^Signed off by HND-03 on/)).toBeVisible();
  await expect(page.getByText("In progress", { exact: true })).toBeVisible();

  await expect
    .poll(async () => {
      const resumed = await request.get(`${AGENT}/resumed`);
      return (await resumed.json()) as string[];
    })
    .toContain("CLM-1004");

  const paid = await request.post("/api/claims/CLM-1004/payments", {
    data: { amount: 1250 },
  });
  expect(paid.ok()).toBe(true);
  await expect(
    page.getByText(/^Paid \$1,250\.00 by UnderCover Agent on/),
  ).toBeVisible({ timeout: 5000 });
  await expect(page.getByText("Decided", { exact: true })).toBeVisible();
});

test("the agent's instructions are shown read only", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Instructions" }).click();
  await expect(
    page.getByRole("heading", { name: "Agent instructions" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Running the queue" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Working a claim" }),
  ).toBeVisible();
  await expect(page.getByText(/You are the UnderCover Agent/)).toHaveCount(1);
  await expect(page.getByRole("textbox")).toHaveCount(0);
});
