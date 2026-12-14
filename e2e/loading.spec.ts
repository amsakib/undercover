import { expect, type Page } from "@playwright/test";
import { DANA, decide, openDialog, signIn, test } from "./helpers";

/** Hold back the app's answer to a path until it's let through, and count how often
 * it's asked. */
async function holdBack(page: Page, path: string) {
  let letThrough: () => void = () => undefined;
  const held = new Promise<void>((resolve) => {
    letThrough = resolve;
  });
  const asked: string[] = [];
  await page.route(`**${path}`, async (route) => {
    asked.push(path);
    await held;
    await route.continue();
  });
  return { asked, letThrough };
}

/** The colors of a button, and how faded it is. */
function look(page: Page, name: string) {
  return page.getByRole("button", { name }).evaluate((button) => {
    const { backgroundColor, color, opacity } = getComputedStyle(button);
    return { backgroundColor, color, opacity };
  });
}

test("a sign-off says it's signing off until it's answered", async ({
  page,
  agent,
}) => {
  await decide(agent, "CLM-1007", "approve", 1250);
  await signIn(page, DANA, "/#/claims/CLM-1007");
  const name = "Sign off $1,250.00 as Dana Whitfield";
  const before = await look(page, name);
  const { asked, letThrough } = await holdBack(page, "/sign-off");
  await page.getByRole("button", { name }).dblclick();
  const busy = page.getByRole("button", { name: "Signing off" });
  await expect(busy).toBeDisabled();
  await expect(busy).toHaveAttribute("aria-busy", "true");
  expect(await look(page, "Signing off")).toEqual(before);
  await expect(
    page.getByRole("button", { name: "Send back", includeHidden: true }),
  ).toBeDisabled();

  const spins = () =>
    busy.evaluate((button) => button.getAnimations({ subtree: true }).length);
  expect(await spins()).toBe(1);
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await spins()).toBe(0);
  await expect(busy).toBeVisible();

  letThrough();
  await expect(
    page.getByText(/^Signed off by Dana Whitfield on/),
  ).toBeVisible();
  expect(asked).toHaveLength(1);
});

test("a start keeps its dialog open until it's answered", async ({
  page,
  agent,
}) => {
  await signIn(page, DANA, "/");
  const { asked, letThrough } = await holdBack(page, "/api/dispatches/start");
  const dialog = await openDialog(page, "Start dispatch");
  await dialog.getByRole("spinbutton", { name: /Claims to work/ }).fill("1");
  await dialog.getByRole("button", { name: "Start dispatch" }).dblclick();
  await expect(dialog.getByRole("button", { name: "Starting" })).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeDisabled();
  for (let i = 0; i < 3; i += 1) await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();

  letThrough();
  await expect(dialog).toHaveCount(0);
  expect(asked).toHaveLength(1);
  const strip = page.getByRole("region", { name: "Dispatch" });
  await expect(strip.getByText("Current dispatch")).toBeVisible();
  await strip.getByText("Details").click();
  const line = await strip.getByText(/^Dispatch \d+, started/).textContent();
  const runId = /^Dispatch (\d+)/.exec(line ?? "")?.[1] ?? "";
  expect((await agent.post(`/api/runs/${runId}/finish`)).ok()).toBe(true);
});

test("the timeline stays where it is when the policy arrives", async ({
  page,
}) => {
  await signIn(page);
  const { letThrough } = await holdBack(page, "/api/policies/*");
  await page.goto("/#/claims/CLM-1002");
  const timeline = page.getByRole("region", { name: "Timeline" });
  await expect(timeline).toBeVisible();
  const loading = page.getByRole("status").filter({ hasText: "the policy" });
  await expect(loading).toBeVisible();
  const before = await timeline.boundingBox();
  letThrough();
  await expect(page.getByText("POL-2002")).toBeVisible();
  await expect(loading).toHaveCount(0);
  expect(await timeline.boundingBox()).toEqual(before);
});
