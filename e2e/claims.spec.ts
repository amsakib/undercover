import { expect, test } from "@playwright/test";
import { AGENT, DANA, decide, MARCUS, queue, signIn } from "./helpers";

test("the queue lists every claim in order", async ({ page }) => {
  await signIn(page, DANA, "/");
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
  await signIn(page, DANA, "/");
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

  await signIn(page, DANA, "/#/claims/CLM-1004");
  await expect(page.getByText("Waiting for sign-off")).toBeVisible();
  await expect(page.getByText("Not paid yet")).toBeVisible();
  await page
    .getByRole("button", { name: "Sign off $1,250.00 as Dana Whitfield" })
    .click();
  await expect(page.getByText(/^Signed off by HND-01 on/)).toBeVisible();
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

test("signing in shows the queue and who is signed in", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByLabel("Email").fill(DANA);
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("didn't match");
  await signIn(page);
  await expect(page.getByText("Dana Whitfield")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Claims queue" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("Marcus can't sign off a payout over the limit", async ({
  page,
  request,
}) => {
  await decide(request, "CLM-1005", "approve", 1250);
  await signIn(page, MARCUS, "/#/claims/CLM-1005");
  await expect(
    page.getByRole("button", { name: "Sign off $1,250.00" }),
  ).toBeDisabled();
  await expect(
    page.getByText(/sign off payouts over the limit can do this/),
  ).toBeVisible();
});

test("the agent's instructions are shown read only", async ({ page }) => {
  await signIn(page, DANA, "/");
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
