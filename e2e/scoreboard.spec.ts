import { expect, test } from "@playwright/test";
import { AGENT, DANA, decide, signIn } from "./helpers";

interface Evaluation {
  run_id: number;
  claims: { claim_id: string }[];
}

test("starting an evaluation on the scoreboard reaches the agent's service", async ({
  page,
  request,
}) => {
  await signIn(page, DANA, "/");
  await page.getByRole("link", { name: "Scoreboard" }).click();
  const form = page.getByRole("form", { name: "Start an evaluation" });
  await form.getByRole("combobox", { name: "Set" }).selectOption("held_out");
  await form.getByRole("checkbox", { name: /five tiny claims/ }).check();
  const agents = form.getByRole("spinbutton", { name: /Claim agents at once/ });
  await expect(agents).toHaveValue("3");
  await agents.fill("5");
  await form.getByRole("button", { name: "Start evaluation" }).click();
  await expect(form.getByText("Evaluation started.")).toBeVisible();
  await expect
    .poll(async () => {
      const starts = await request.get(`${AGENT}/starts`);
      return (await starts.json()) as unknown[];
    })
    .toContainEqual({
      run: "evaluation",
      concurrency: 5,
      eval_set: "held_out",
      tiny: true,
    });
});

test("an evaluation played out through the API shows on the scoreboard", async ({
  page,
  request,
}) => {
  const run = (await (
    await request.post("/api/evaluations", {
      data: {
        concurrency: 5,
        model: "stub",
        reasoning_effort: "none",
        eval_set: "held_out",
        tiny: true,
      },
    })
  ).json()) as Evaluation;
  const id = String(run.run_id);
  await decide(request, `E${id}-CLM-1104`, "approve", 250);
  await decide(request, `E${id}-CLM-1112`, "decline", 0);
  await request.post(`/api/runs/${id}/finish`);

  await signIn(page, DANA, "/#/scoreboard");
  const row = page
    .getByRole("table", { name: "Evaluations" })
    .getByRole("row", { name: new RegExp(`Evaluation ${id}`) });
  await expect(row).toContainText("Held-out set (tiny)");
  await expect(row).toContainText("Finished");
  await expect(row).toContainText("40%");
  // Two claims graded B 1.85 by the judge's stand-in, three undecided ones F 0
  await expect(row).toContainText("0.74 of 3");
  await expect(row).toContainText("$0.0008");
  await row.getByRole("link", { name: `Evaluation ${id}` }).click();

  await expect(
    page.getByRole("heading", { name: `Evaluation ${id}` }),
  ).toBeVisible();
  const miss = page.getByRole("row", { name: new RegExp(`E${id}-CLM-1112`) });
  await expect(miss).toContainText("Miss");
  await expect(miss).toContainText("$1,500.00");
  await expect(miss).toContainText("B 1.85");
  await expect(miss).toContainText("YesNo");
  await miss.getByRole("link", { name: `E${id}-CLM-1112` }).click();
  await expect(page.getByText(`Reasons for E${id}-CLM-1112.`)).toBeVisible();
  await expect(page.getByText(/Nobody signs off an evaluation/)).toBeVisible();
});
