import { expect } from "@playwright/test";
import { DANA, MARCUS, menu, signIn, test } from "./helpers";

test("Dana changes the spending limit after a confirmation", async ({
  page,
}) => {
  await signIn(page, DANA, "/#/settings");
  const limit = page.getByLabel("Spending limit for each round");
  await expect(limit).toHaveValue("0.5");
  await limit.fill("0.75");
  await page.getByRole("button", { name: "Save settings" }).click();
  const dialog = page.getByRole("dialog", { name: "Save the settings?" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Save settings" }).click();
  await expect(dialog).toBeHidden();
  const changes = page.getByRole("list", { name: "Changes" });
  await expect(changes).toContainText("Dana Whitfield");
  await expect(changes).toContainText("changed the spending limit");
  await page.reload();
  await expect(page.getByLabel("Spending limit for each round")).toHaveValue(
    "0.75",
  );
});

test("Marcus sees the settings read only", async ({ page }) => {
  await signIn(page, MARCUS, "/#/settings");
  await expect(page.getByLabel("Approval limit")).toBeDisabled();
  await expect(
    page.getByText(/sign off payouts over the limit can do this/),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Save settings" })).toHaveCount(
    0,
  );
});

test("dark mode changes the page and stays after a reload", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signIn(page);
  await menu(page).click();
  const background = () =>
    page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(await background()).toBe("rgb(240, 244, 245)");
  await page.getByLabel("Dark").check();
  expect(await background()).toBe("rgb(6, 31, 41)");
  await page.reload();
  await menu(page).click();
  await expect(page.getByLabel("Dark")).toBeChecked();
  expect(await background()).toBe("rgb(6, 31, 41)");
});

test("the Agent page shows version 1 under Versions", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Agent" }).click();
  await page.getByRole("link", { name: "Versions" }).click();
  await expect(
    page.getByRole("heading", { name: "Version 1, the current version" }),
  ).toBeVisible();
  await expect(page.getByText(/You are the UnderCover Agent/)).toHaveCount(1);
  const rows = page.getByRole("table", { name: "Versions" }).getByRole("row");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(1)).toContainText("gpt-6-luna at low");
});
