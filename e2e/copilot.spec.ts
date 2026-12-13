import { expect, type Page } from "@playwright/test";
import { DANA, decide, MARCUS, signIn, test } from "./helpers";

function copilot(page: Page) {
  return page.getByRole("complementary", { name: "Copilot" });
}

function box(page: Page) {
  return copilot(page).getByRole("textbox", { name: "Ask the Copilot" });
}

async function ask(page: Page, message: string) {
  await box(page).fill(message);
  await box(page).press("Enter");
}

/** A tool's card, by its name and main input. */
function card(page: Page, name: string) {
  return copilot(page).getByRole("listitem").filter({ hasText: name });
}

test("a lookup shows each card before the turn ends, then a formatted answer", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1009", "approve", 1250);
  await signIn(page);
  await ask(page, "Why does CLM-1009 need me?");
  const claim = card(page, "get_claim CLM-1009");
  await expect(claim).toContainText("Working");
  await expect(box(page)).toBeDisabled();
  await expect(claim).toContainText("Done in");
  await expect(copilot(page).getByRole("status")).toContainText("Working");
  const term = card(page, "lookup_term unattended");
  await expect(term).toBeVisible();
  await expect(copilot(page).getByRole("table")).toHaveCount(0);

  const table = copilot(page).getByRole("table");
  await expect(table).toContainText("$1,250.00");
  await expect(
    copilot(page).getByText(/2 model calls · under \$0\.01/),
  ).toBeVisible();
  await expect(
    copilot(page).getByRole("link", { name: "our site" }),
  ).toHaveCount(0);
  await expect(copilot(page).getByText("See our site.")).toBeVisible();
  await expect(copilot(page).getByRole("img")).toHaveCount(0);

  await term.getByText("lookup_term").click();
  await expect(term).toContainText("Left where nobody is watching it.");
  await expect(term).toContainText("data/knowledge/glossary.json");
  await expect(term).toContainText("Claims operations");

  await table.getByRole("link", { name: "CLM-1009" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "CLM-1009" }),
  ).toBeVisible();
  await expect(box(page)).toBeEnabled();
});

test("Sign off and pay pays after a reload, and the claim's page shows it", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1012", "approve", 1250);
  await signIn(page, DANA, "/#/claims/CLM-1012");
  await ask(page, "Sign off CLM-1012");
  const confirmation = copilot(page).getByRole("region", {
    name: "Confirm the sign-off",
  });
  await expect(confirmation).toContainText("$1,250.00");
  await page.reload();
  await expect(confirmation).toContainText("CLM-1012");
  await expect(confirmation).toContainText("Reasons for CLM-1012.");
  await expect(box(page)).toBeDisabled();
  await expect(page.getByText("Not paid yet")).toBeVisible();

  await confirmation.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(
    copilot(page).getByText("CLM-1012 is signed off and paid."),
  ).toBeVisible();
  await expect(
    page.getByText(/^Paid \$1,250\.00 by Dana Whitfield on/),
  ).toBeVisible();
});

test("Cancel pays nothing, and an earlier conversation opens from the list", async ({
  page,
  agent,
  browser,
}) => {
  await decide(agent, "CLM-1013", "approve", 1250);
  await signIn(page, DANA, "/#/claims/CLM-1013");
  await ask(page, "Sign off CLM-1013");
  await copilot(page).getByRole("button", { name: "Cancel" }).click();
  await expect(
    copilot(page).getByText("I haven't signed it off."),
  ).toBeVisible();
  await expect(card(page, "sign_off_claim")).toContainText(
    "Canceled. Nothing was paid.",
  );
  await expect(page.getByText("Not paid yet")).toBeVisible();

  await copilot(page).getByRole("button", { name: "New conversation" }).click();
  await expect(copilot(page).getByText("Hello Dana")).toBeVisible();
  await ask(page, "A second conversation");
  await expect(copilot(page).getByText("You said: A second")).toBeVisible();
  const earlier = copilot(page).getByRole("button", {
    name: "Earlier conversations",
  });
  const list = copilot(page).getByRole("list", {
    name: "Earlier conversations",
  });
  await earlier.click();
  await expect(list.getByRole("button").first()).toContainText(
    "A second conversation",
  );
  await list.getByRole("button", { name: "Sign off CLM-1013" }).click();
  await expect(
    copilot(page).getByText("I haven't signed it off."),
  ).toBeVisible();

  const context = await browser.newContext();
  const marcus = await context.newPage();
  await signIn(marcus, MARCUS);
  await copilot(marcus)
    .getByRole("button", { name: "Earlier conversations" })
    .click();
  await expect(
    copilot(marcus).getByText("You have no earlier conversations."),
  ).toBeVisible();
  await context.close();
});

test("an action and a refusal show on their cards", async ({ page, agent }) => {
  await signIn(page);
  await ask(page, "Start a dispatch with 10 agents");
  const action = card(page, "start_dispatch 10");
  await expect(action).toContainText("Done in");
  await expect(
    copilot(page).getByText("The dispatch has started."),
  ).toBeVisible();
  await ask(page, "Start a dispatch again");
  await expect(action.last()).toContainText("Refused");
  await expect(action.last()).toContainText("A dispatch is running");

  const run = await page.waitForResponse("**/api/dispatches/latest");
  const { run_id } = (await run.json()) as { run_id: number };
  const finished = await agent.post(`/api/runs/${String(run_id)}/finish`);
  expect(finished.ok()).toBe(true);
});

test("the sidebar collapses to a tab, and opens over a narrow page", async ({
  page,
}) => {
  await signIn(page);
  const beside = await page.getByRole("main").boundingBox();
  const bar = await copilot(page).boundingBox();
  expect(beside && bar && beside.x + beside.width <= bar.x).toBe(true);

  await page.setViewportSize({ width: 900, height: 800 });
  await expect
    .poll(async () => (await page.getByRole("main").boundingBox())?.width)
    .toBeGreaterThan(850);
  await copilot(page)
    .getByRole("button", { name: "Collapse the Copilot" })
    .click();
  await expect(copilot(page)).toHaveCount(0);
  await page.reload();
  await page.getByRole("button", { name: "Open the Copilot" }).click();
  await expect(box(page)).toBeVisible();
});
