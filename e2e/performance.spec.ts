import { expect } from "@playwright/test";
import {
  askedFor,
  DANA,
  decide,
  expectWholeTables,
  openDialog,
  signIn,
  test,
} from "./helpers";

test("an evaluation started on the Performance page shows its scores there", async ({
  page,
  agent,
}) => {
  await signIn(page, DANA, "/");
  await page.getByRole("link", { name: "Performance" }).click();
  const form = await openDialog(page, "New evaluation");
  await form.getByRole("combobox", { name: "Set" }).selectOption("held_out");
  await form.getByRole("checkbox", { name: /five tiny claims/ }).check();
  const agents = form.getByRole("spinbutton", { name: /Claim agents at once/ });
  await expect(agents).toHaveValue("3");
  await agents.fill("5");
  const asked = await askedFor(page, "/api/evaluations/start", () =>
    form.getByRole("button", { name: "Start evaluation" }).click(),
  );
  const id = String(asked.run_id);
  expect(asked).toEqual({ operation: "work_run", run_id: Number(id) });
  await expect(form).toHaveCount(0);

  await decide(agent, `E${id}-CLM-1104`, "approve", 250);
  await decide(agent, `E${id}-CLM-1112`, "decline", 0);
  await agent.post(`/api/runs/${id}/finish`);

  const row = page
    .getByRole("table", { name: "Evaluations" })
    .getByRole("row", { name: new RegExp(`Evaluation ${id}`) });
  await expect(row).toContainText("Held-out set (tiny)");
  await expect(row).toContainText("Finished");
  await expect(row).toContainText("40%");
  // Two claims graded B 1.85 by the judge's stand-in, three undecided ones F 0
  await expect(row).toContainText("0.74 of 3");
  await expectWholeTables(page);
  await row.getByRole("link", { name: `Evaluation ${id}` }).click();

  await expect(
    page.getByRole("heading", { name: `Evaluation ${id}` }),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Scores" })).toContainText(
    "Judge cost under $0.01",
  );
  const miss = page.getByRole("row", { name: new RegExp(`E${id}-CLM-1112`) });
  await expect(miss).toContainText("Miss");
  await expect(miss).toContainText("$1,500.00");
  await miss.getByRole("button", { name: /^Details/ }).click();
  const details = page.locator(".claim-details");
  await expect(details).toContainText(`Reasons for E${id}-CLM-1112.`);
  await expect(details).toContainText("B 1.85");
  await expectWholeTables(page);
  await miss.getByRole("link", { name: `E${id}-CLM-1112` }).click();
  await expect(page.getByText(`Reasons for E${id}-CLM-1112.`)).toBeVisible();
  await expect(page.getByText(/Nobody signs off an evaluation/)).toBeVisible();
});
