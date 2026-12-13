import { expect } from "@playwright/test";
import { askedFor, DANA, expectWholeTables, signIn, test } from "./helpers";

test("Dana starts a round, and approves its proposal after seeing its diff", async ({
  page,
  agent,
}) => {
  await signIn(page, DANA, "/#/agent/improvement");
  await expect(page.getByText(/No rounds yet/)).toBeVisible();
  await page.getByRole("button", { name: "Start a round" }).click();
  const starting = page.getByRole("dialog", { name: "Start a round?" });
  const asked = await askedFor(page, "/api/rounds/start", () =>
    starting.getByRole("button", { name: "Start a round" }).click(),
  );
  await expect(starting).toBeHidden();
  const roundId = Number(asked.round_id);
  expect(asked).toEqual({ operation: "work_round", round_id: roundId });

  const current = await agent.get("/api/configuration/current/agent");
  const { instructions } = (await current.json()) as { instructions: string };
  await agent.post(`/api/rounds/${String(roundId)}/stage`, {
    data: { stage: "improver_working", progress: 0 },
  });
  const more = Array.from(
    { length: 60 },
    (_, i) => `\n- Check number ${String(i)}.`,
  ).join("");
  const proposed = await agent.post(`/api/rounds/${String(roundId)}/proposal`, {
    data: {
      kind: "change",
      instructions: `${instructions}\nCheck every receipt against the items.${more}`,
      model: "openai/gpt-6-luna",
      reasoning_effort: "medium",
      reason: "The agent missed receipts that didn't match.",
    },
  });
  expect(proposed.ok()).toBe(true);

  const open = page.getByRole("region", { name: "The open round" });
  await expect(
    open.getByText("The agent missed receipts that didn't match."),
  ).toBeVisible();
  await expect(open.getByText(/at low → gpt-6-luna at medium/)).toBeVisible();
  await expect(
    open.getByLabel("Added: Check every receipt against the items."),
  ).toBeVisible();
  await open.getByRole("heading", { name: "Round 1" }).scrollIntoViewIfNeeded();
  for (const name of ["Approve", "Reject"])
    await expect(open.getByRole("button", { name })).toBeInViewport({
      ratio: 1,
    });
  await open.getByRole("button", { name: "Approve" }).click();
  const dialog = page.getByRole("dialog", { name: "Approve this version?" });
  const review = await askedFor(
    page,
    `/api/rounds/${String(roundId)}/approve`,
    () => dialog.getByRole("button", { name: "Approve" }).click(),
  );
  await expect(dialog).toBeHidden();
  const found = await agent.get(`/api/rounds/${String(roundId)}`);
  const { decisions } = (await found.json()) as {
    decisions: { decision_id: number; decided_by: string }[];
  };
  expect(decisions).toHaveLength(1);
  expect(decisions[0].decided_by).toBe("HND-01");
  expect(review).toEqual({
    operation: "carry_round_on",
    round_id: roundId,
    proposal_id: decisions[0].decision_id,
  });
  await agent.post(`/api/rounds/${String(roundId)}/finish`);
  await expect(page.getByText("No round is open")).toBeVisible();
  await expectWholeTables(page);
  await page.getByRole("link", { name: "Versions" }).click();
  await expect(page.getByRole("table", { name: "Versions" })).toBeVisible();
  await expectWholeTables(page);
});
