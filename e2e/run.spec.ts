import { expect, type Page } from "@playwright/test";
import {
  askedFor,
  claimRow,
  DANA,
  decide,
  openDialog,
  queue,
  signIn,
  test,
} from "./helpers";

const strip = (page: Page) => page.getByRole("region", { name: "Dispatch" });

/** Start a dispatch of some claims, and return its id and its claims' ids. */
async function dispatch(page: Page, claims: number) {
  const dialog = await openDialog(page, "Start dispatch");
  const agents = dialog.getByRole("spinbutton", {
    name: /Claim agents at once/,
  });
  await expect(agents).toHaveValue("3");
  await agents.fill("5");
  const limit = dialog.getByRole("spinbutton", { name: /Claims to work/ });
  await expect(limit).toHaveValue("5");
  await limit.fill(String(claims));
  const asked = await askedFor(page, "/api/dispatches/start", () =>
    dialog.getByRole("button", { name: "Start dispatch" }).click(),
  );
  await expect(dialog).toHaveCount(0);
  const runId = Number(asked.run_id);
  expect(asked).toEqual({ operation: "work_run", run_id: runId });
  await strip(page)
    .getByRole("button", { name: "Show only its claims" })
    .click();
  return { runId, claimIds: await claimsShown(page, claims) };
}

/** The ids of the claims the page lists, once it lists so many. */
async function claimsShown(page: Page, count: number) {
  const ids = queue(page).locator(".mono");
  await expect(ids).toHaveCount(count);
  return ids.allTextContents();
}

test("a dispatch started on the Claims page shows its claims and summary", async ({
  page,
  agent,
}) => {
  await signIn(page, DANA, "/");
  const panel = strip(page);
  const { runId, claimIds } = await dispatch(page, 2);
  await expect(
    panel.getByRole("heading", { name: "Current dispatch" }),
  ).toBeVisible();
  await panel.getByText("Details").click();
  await expect(panel.getByText(/5 claim agents at once/)).toBeVisible();

  const again = await openDialog(page, "Start dispatch");
  await again.getByRole("button", { name: "Start dispatch" }).click();
  await expect(again.getByRole("alert")).toContainText("A dispatch is running");
  await again.getByRole("button", { name: "Cancel" }).click();

  const [declined = "", held = ""] = claimIds;
  await decide(agent, declined, "decline", 0);
  await decide(agent, held, "approve", 1250);
  await agent.post(`/api/claims/${declined}/work-periods`, {
    data: {
      run_id: runId,
      started_at: "2026-12-01T10:00:00+00:00",
      finished_at: "2026-12-01T10:00:42+00:00",
    },
  });
  await agent.post(`/api/runs/${String(runId)}/finish`);

  await expect(
    panel.getByRole("heading", { name: "Latest dispatch" }),
  ).toBeVisible();
  const row = claimRow(page, declined);
  await expect(row).toContainText("Declined");
  await expect(row).toContainText("42s");
  const summary = panel.getByRole("list", { name: "Summary" });
  await expect(summary).toContainText("declined");
  await expect(summary).toContainText(
    `${held}: $1,250.00 waiting for a handler's sign-off`,
  );
});

test("a dispatch and a claim are stopped, and resumed from the dashboard", async ({
  page,
  agent,
}) => {
  await signIn(page, DANA, "/");
  const panel = strip(page);
  const { runId, claimIds } = await dispatch(page, 3);
  const [first = "", second = "", third = ""] = claimIds;
  const row = (claimId: string) => claimRow(page, claimId);
  for (const claimId of [first, second])
    await agent.post(`/api/claims/${claimId}/start`, {
      data: { thread_id: `${claimId}-e2e` },
    });

  await expect(row(first)).toContainText("In progress");
  const moving = () => page.evaluate(() => document.getAnimations().length);
  expect(await moving()).toBeGreaterThan(0);
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await moving()).toBe(0);
  await page.emulateMedia({ reducedMotion: null });

  await row(first).getByRole("button", { name: "Stop" }).click();
  await expect(
    row(first).getByRole("button", { name: "Stopping" }),
  ).toBeDisabled();
  await agent.post(`/api/claims/${first}/stopped`);
  await expect(row(first)).toContainText("Stopped");

  await panel.getByRole("button", { name: "Stop dispatch" }).click();
  await expect(
    panel.getByText(/^Stopped by Dana Whitfield\. Each claim stops/),
  ).toBeVisible();
  await agent.post(`/api/runs/${String(runId)}/finish`);
  await expect(
    panel.getByText("Why it stopped: Stopped by Dana Whitfield"),
  ).toBeVisible();
  await panel.getByText("Details").click();
  const summary = panel.getByRole("list", { name: "Summary" });
  await expect(summary).toContainText(`Stopped: ${first}, ${second}`);
  await expect(summary).toContainText(`Not started: ${third}`);

  await row(first).getByRole("link").first().click();
  await expect(page.getByText(/with its progress kept/)).toBeVisible();
  expect(
    await askedFor(page, `/api/claims/${first}/resume`, () =>
      page.getByRole("button", { name: "Resume" }).click(),
    ),
  ).toEqual({ operation: "carry_claim_on", claim_id: first });
  await agent.post(`/api/claims/${first}/take`, {
    data: { taken_by: "resume" },
  });
  await expect(page.getByText("Working", { exact: true })).toBeVisible();

  await page.goto("/");
  const resumed = await askedFor(
    page,
    `/api/dispatches/${String(runId)}/resume`,
    () =>
      panel
        .getByRole("button", { name: "Resume dispatch (2 claims left)" })
        .click(),
  );
  await panel.getByRole("button", { name: "Show only its claims" }).click();
  await expect.poll(() => claimsShown(page, 2)).toEqual([second, third]);
  await agent.post(`/api/claims/${second}/take`, {
    data: { taken_by: "dispatch" },
  });
  for (const claimId of [first, second, third])
    await decide(agent, claimId, "decline", 0);
  await agent.post(`/api/runs/${String(resumed.run_id)}/finish`);
  await expect(
    panel.getByRole("heading", { name: "Latest dispatch" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("button", { name: /Resume dispatch/ }),
  ).toHaveCount(0);
});
