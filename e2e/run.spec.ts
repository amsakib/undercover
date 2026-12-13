import { expect } from "@playwright/test";
import { askedFor, DANA, decide, signIn, test } from "./helpers";

test("a dispatch started on the Claims page shows its claims and summary", async ({
  page,
  agent,
}) => {
  await signIn(page, DANA, "/");
  const panel = page.getByRole("region", { name: "Dispatch" });
  const form = panel.getByRole("form", { name: "Start a dispatch" });
  const agents = form.getByRole("spinbutton", { name: /Claim agents at once/ });
  await expect(agents).toHaveValue("3");
  await agents.fill("5");
  const limit = form.getByRole("spinbutton", { name: /Claims to work/ });
  await expect(limit).toHaveValue("5");
  await limit.fill("2");
  const asked = await askedFor(page, "/api/dispatches/start", () =>
    form.getByRole("button", { name: "Start dispatch" }).click(),
  );
  const runId = Number(asked.run_id);
  expect(asked).toEqual({ operation: "work_run", run_id: runId });
  await expect(form.getByText("Dispatch started.")).toBeVisible();
  await expect(
    panel.getByRole("heading", { name: "Current dispatch" }),
  ).toBeVisible();
  await expect(panel.getByText(/5 claim agents at once/)).toBeVisible();

  await form.getByRole("button", { name: "Start dispatch" }).click();
  await expect(form.getByText("A dispatch is running")).toBeVisible();

  const claims = panel
    .getByRole("table", { name: "Dispatch claims" })
    .getByRole("link");
  await expect(claims).toHaveCount(2);
  const [declined = "", held = ""] = await claims.allTextContents();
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
    panel.getByRole("heading", { name: "Last dispatch" }),
  ).toBeVisible();
  const row = panel.getByRole("row", { name: declined });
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
  const panel = page.getByRole("region", { name: "Dispatch" });
  const form = panel.getByRole("form", { name: "Start a dispatch" });
  await form.getByRole("spinbutton", { name: /Claims to work/ }).fill("3");
  const asked = await askedFor(page, "/api/dispatches/start", () =>
    form.getByRole("button", { name: "Start dispatch" }).click(),
  );
  const claims = panel
    .getByRole("table", { name: "Dispatch claims" })
    .getByRole("link");
  await expect(claims).toHaveCount(3);
  const [first = "", second = "", third = ""] = await claims.allTextContents();
  const row = (claimId: string) => panel.getByRole("row", { name: claimId });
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
  await agent.post(`/api/runs/${String(asked.run_id)}/finish`);
  await expect(
    panel.getByText("Why it stopped: Stopped by Dana Whitfield"),
  ).toBeVisible();
  const summary = panel.getByRole("list", { name: "Summary" });
  await expect(summary).toContainText(`Stopped: ${first}, ${second}`);
  await expect(summary).toContainText(`Not started: ${third}`);

  await row(first).getByRole("link").click();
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
    `/api/dispatches/${String(asked.run_id)}/resume`,
    () =>
      panel
        .getByRole("button", { name: "Resume dispatch (2 claims left)" })
        .click(),
  );
  await expect(claims).toHaveText([second, third]);
  await agent.post(`/api/claims/${second}/take`, {
    data: { taken_by: "dispatch" },
  });
  for (const claimId of [first, second, third])
    await decide(agent, claimId, "decline", 0);
  await agent.post(`/api/runs/${String(resumed.run_id)}/finish`);
  await expect(
    panel.getByRole("heading", { name: "Last dispatch" }),
  ).toBeVisible();
  await expect(
    panel.getByRole("button", { name: /Resume dispatch/ }),
  ).toHaveCount(0);
});
