import { expect, test } from "@playwright/test";
import { AGENT, DANA, signIn } from "./helpers";

test("Dana starts a round, which reaches the agent's service as hers", async ({
  page,
  request,
}) => {
  await signIn(page, DANA, "/#/improvement");
  await expect(page.getByText(/No rounds yet/)).toBeVisible();
  await page.getByRole("button", { name: "Start a round" }).click();
  const dialog = page.getByRole("dialog", { name: "Start a round?" });
  await dialog.getByRole("button", { name: "Start a round" }).click();
  await expect(dialog).toBeHidden();
  await expect
    .poll(async () => {
      const starts = await request.get(`${AGENT}/starts`);
      return (await starts.json()) as unknown[];
    })
    .toContainEqual({ run: "round", handler_id: "HND-01" });
});

test("Dana approves a proposal after seeing its diff and confirming", async ({
  page,
  request,
}) => {
  const created = await request.post("/api/rounds", {
    data: { started_by: "HND-01" },
  });
  expect(created.ok()).toBe(true);
  const { round_id: roundId } = (await created.json()) as { round_id: number };
  const current = await request.get("/api/configuration/current/agent");
  const { instructions } = (await current.json()) as { instructions: string };
  await request.post(`/api/rounds/${String(roundId)}/stage`, {
    data: { stage: "improver_working", progress: 0 },
  });
  const proposed = await request.post(
    `/api/rounds/${String(roundId)}/proposal`,
    {
      data: {
        kind: "change",
        instructions: `${instructions}\nCheck every receipt against the items.`,
        model: "openai/gpt-6-luna",
        reasoning_effort: "medium",
        reason: "The agent missed receipts that didn't match.",
      },
    },
  );
  expect(proposed.ok()).toBe(true);

  await signIn(page, DANA, "/#/improvement");
  const open = page.getByRole("region", { name: "The open round" });
  await expect(
    open.getByText("The agent missed receipts that didn't match."),
  ).toBeVisible();
  await expect(
    open.getByText(/at low → openai\/gpt-6-luna at medium/),
  ).toBeVisible();
  await expect(
    open.getByLabel("Added: Check every receipt against the items."),
  ).toBeVisible();
  await open.getByRole("button", { name: "Approve" }).click();
  const dialog = page.getByRole("dialog", { name: "Approve this version?" });
  await dialog.getByRole("button", { name: "Approve" }).click();
  await expect(dialog).toBeHidden();
  await expect
    .poll(async () => {
      const starts = await request.get(`${AGENT}/starts`);
      return (await starts.json()) as unknown[];
    })
    .toContainEqual({
      run: "decision",
      round_id: roundId,
      decision: "approve",
      reason: "",
      handler_id: "HND-01",
    });
});
