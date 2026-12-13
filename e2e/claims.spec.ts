import { expect } from "@playwright/test";
import {
  claimRow,
  DANA,
  decide,
  MARCUS,
  menu,
  payloads,
  queue,
  signIn,
  test,
} from "./helpers";

test("the queue lists every claim in order", async ({ page }) => {
  await signIn(page, DANA, "/");
  await expect(
    page.getByRole("heading", { level: 1, name: "Claims" }),
  ).toBeVisible();
  const rows = queue(page).getByRole("row");
  await expect(rows).toHaveCount(27);
  await expect(rows.nth(1)).toContainText("CLM-1001");
  await expect(rows.nth(1)).toContainText("Maya Patel");
  await expect(page.getByRole("button", { name: "All 26" })).toBeVisible();
});

test("a decided claim shows the decision, reasons and steps", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1003", "decline", 0);
  await signIn(page, DANA, "/");
  await page.getByRole("button", { name: /^Decided/ }).click();
  const row = claimRow(page, "CLM-1003");
  await expect(row).toContainText("Decided");
  await expect(row).toContainText("Declined");
  await row.getByRole("link").click();
  await expect(page.getByText("Reasons for CLM-1003.")).toBeVisible();
  await expect(
    page
      .getByRole("region", { name: "Decision", exact: true })
      .getByText("Declined"),
  ).toBeVisible();
  await expect(
    page.getByText("Relied on: Section 5. Baggage and Personal Effects"),
  ).toBeVisible();
  const timeline = page.getByRole("region", { name: "Timeline" });
  await timeline.getByText("Agent", { exact: true }).first().click();
  await expect(timeline.getByText("Working on CLM-1003.")).toBeVisible();
  await page.goBack();
  await expect(
    page.getByRole("heading", { level: 1, name: "Claims" }),
  ).toBeVisible();
});

test("a sign-off on the dashboard pays and tells the agent's service", async ({
  page,
  request,
  agent,
}) => {
  await decide(agent, "CLM-1004", "approve", 1250);
  const early = await agent.post("/api/claims/CLM-1004/payments", {
    data: { amount: 1250 },
  });
  expect(early.status()).toBe(403);

  await signIn(page, DANA, "/");
  await expect(
    page.getByRole("region", { name: "Payouts held" }),
  ).toContainText("$1,250.00 held");
  await page.getByRole("link", { name: "Review CLM-1004" }).click();
  await expect(page.getByText("Waiting for sign-off")).toBeVisible();
  await expect(page.getByText("Not paid yet")).toBeVisible();
  await page
    .getByRole("button", { name: "Sign off $1,250.00 as Dana Whitfield" })
    .click();
  await expect(
    page.getByText(/^Signed off by Dana Whitfield on/),
  ).toBeVisible();
  await expect(
    page.getByText(/^Paid \$1,250\.00 by Dana Whitfield on/),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Timeline" }).locator(".entry-title"),
  ).toHaveText(["Agent", "Decided", "Signed off", "Paid"]);

  await expect
    .poll(() => payloads(request))
    .toContainEqual({ operation: "resume_claim", claim_id: "CLM-1004" });
  const again = await agent.post("/api/claims/CLM-1004/payments", {
    data: { amount: 1250 },
  });
  expect(again.status()).toBe(403);
});

test("sending a claim back shows the old decision, the note and the new status", async ({
  page,
  request,
  agent,
}) => {
  await decide(agent, "CLM-1006", "approve", 1250);
  await signIn(page, DANA, "/#/claims/CLM-1006");
  const note = "The receipt covers two nights, but the delay was one.";
  const send = page.getByRole("button", { name: "Send back" });
  await page.getByText("Or send it back with a note").click();
  await expect(send).toBeDisabled();
  await page.getByRole("textbox", { name: "Note to the agent" }).fill(note);
  await send.click();

  const sentBack = page.getByRole("region", { name: "Decisions sent back" });
  await expect(sentBack).toContainText(note);
  await expect(sentBack).toContainText("Sent back by Dana Whitfield");
  await expect(sentBack).toContainText("$1,250.00");
  await expect(sentBack).toContainText("Reasons for CLM-1006.");
  await expect(
    page.getByText("Sent back", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByText(/the next dispatch will/)).toBeVisible();
  await expect
    .poll(() => payloads(request))
    .toContainEqual({ operation: "resume_claim", claim_id: "CLM-1006" });

  await page.getByRole("link", { name: "Back to claims" }).click();
  await expect(claimRow(page, "CLM-1006")).toContainText("Sent back");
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
    page.getByRole("heading", { level: 1, name: "Claims" }),
  ).toBeVisible();
  await menu(page).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("Marcus can't sign off a payout over the limit", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1005", "approve", 1250);
  await signIn(page, MARCUS, "/#/claims/CLM-1005");
  await expect(
    page.getByRole("button", { name: "Sign off $1,250.00" }),
  ).toBeDisabled();
  await expect(
    page.getByText(/sign off payouts over the limit can do this/),
  ).toBeVisible();
});
