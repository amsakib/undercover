import { expect, type Page } from "@playwright/test";
import { claimRow, decide, menu, queue, signIn, test } from "./helpers";

const copilot = (page: Page) =>
  page.getByRole("complementary", { name: "Copilot" });
const button = (page: Page) =>
  page.getByRole("button", { name: "Copilot", exact: true });

const PAGES = [
  "#/",
  "#/claims/CLM-1001",
  "#/performance",
  "#/agent/improvement",
  "#/agent/versions",
  "#/settings",
];

/** How far the page reaches past the window, sideways. */
function cutOff(page: Page) {
  return page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
}

test("the header stays as it is with the Copilot open or closed", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await signIn(page);
  const header = page.getByRole("banner").first();
  const places = () =>
    header.evaluate((element) =>
      [element, ...element.querySelectorAll("a, button")].map((part) => {
        const { x, y, width, height } = part.getBoundingClientRect();
        return [x, y, width, height];
      }),
    );
  await expect(copilot(page)).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  const open = await places();
  const beside = await page.getByRole("main").boundingBox();
  const bar = await copilot(page).boundingBox();
  expect(beside && bar && beside.x + beside.width <= bar.x).toBe(true);
  expect(bar?.y).toBeGreaterThanOrEqual(open[0][1] + open[0][3]);

  await button(page).click();
  await expect(copilot(page)).toHaveCount(0);
  expect(await places()).toEqual(open);
  for (const [, , , height] of open.slice(1)) expect(height).toBeLessThan(48);
});

test("the Copilot opens over a narrower page", async ({ page }) => {
  await page.setViewportSize({ width: 1200, height: 800 });
  await signIn(page);
  await expect(copilot(page)).toHaveCount(0);
  const width = (await page.getByRole("main").boundingBox())?.width;
  await button(page).click();
  await expect(copilot(page)).toBeVisible();
  expect((await page.getByRole("main").boundingBox())?.width).toBe(width);
  await page.reload();
  await expect(copilot(page)).toBeVisible();
});

test("the menu works by keyboard", async ({ page }) => {
  await signIn(page);
  await menu(page).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Settings" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("link", { name: "Settings" })).toHaveCount(0);
  await expect(menu(page)).toBeFocused();
});

test("every page fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await expect(page.getByRole("navigation", { name: "Pages" })).toBeInViewport({
    ratio: 1,
  });
  await expect(button(page)).toBeInViewport({ ratio: 1 });
  await expect(menu(page)).toBeInViewport({ ratio: 1 });
  for (const path of PAGES) {
    await page.goto(`/${path}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText(/^Loading/)).toHaveCount(0);
    expect(await cutOff(page), path).toBeLessThanOrEqual(0);
  }
  await button(page).click();
  const bar = await copilot(page).boundingBox();
  expect(bar?.width).toBe(390);
});

test("a laptop shows six claims or more beside the Copilot", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1014", "approve", 1250);
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await expect(copilot(page)).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Payouts held" }),
  ).toBeVisible();
  await expect(queue(page).getByRole("row").nth(6)).toBeInViewport({
    ratio: 1,
  });
  const hidden = await queue(page).evaluate(
    (table) =>
      table.scrollWidth - (table.parentElement?.clientWidth ?? Infinity),
  );
  expect(hidden).toBeLessThanOrEqual(0);
});

test("a phone shows a claim with its status and action", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1014", "approve", 1250);
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  const card = claimRow(page, "CLM-1014");
  const review = card.getByRole("link", { name: "Review CLM-1014" });
  await review.scrollIntoViewIfNeeded();
  await expect(review).toBeInViewport({ ratio: 1 });
  await expect(card.getByText("Waiting for sign-off")).toBeInViewport({
    ratio: 1,
  });
});

test("a laptop shows a held claim's decision and its answer without scrolling", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1014", "approve", 1250);
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto("/#/claims/CLM-1014");
  await expect(copilot(page)).toBeVisible();
  const decision = page.getByRole("region", { name: "Decision", exact: true });
  const timeline = page.getByRole("region", { name: "Timeline" });
  for (const shown of [
    page.getByRole("heading", { level: 1 }),
    decision.getByText("$1,250.00", { exact: true }).first(),
    decision.getByRole("button", { name: /^Sign off/ }),
    timeline.locator(".entry").first(),
  ])
    await expect(shown).toBeInViewport({ ratio: 1 });
});
