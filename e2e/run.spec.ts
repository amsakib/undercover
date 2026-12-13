import { expect } from "@playwright/test";
import { askedFor, DANA, decide, signIn, test } from "./helpers";

test("a dispatch started on the queue page shows its claims and summary", async ({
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
