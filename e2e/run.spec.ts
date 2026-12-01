import { expect, test, type APIRequestContext } from "@playwright/test";

const AGENT = "http://127.0.0.1:8003";

interface Run {
  run_id: number;
  claims: { claim_id: string }[];
}

async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  await request.post(`/api/claims/${claimId}/start`, {
    data: { thread_id: `${claimId}-e2e` },
  });
  await request.post(`/api/claims/${claimId}/decision`, {
    data: {
      decision,
      payout,
      reasons: "Played out by the test.",
      policy_section: "Section 3. Trip Delay",
    },
  });
}

test("a dispatch played out through the API shows its claims and summary", async ({
  page,
  request,
}) => {
  const run = (await (
    await request.post("/api/dispatches", {
      data: { concurrency: 3, model: "stub", reasoning_effort: "none" },
    })
  ).json()) as Run;
  const ids = run.claims.map((c) => c.claim_id);
  expect(ids).toContain("CLM-1022");

  await page.goto("/");
  const panel = page.getByRole("region", { name: "Dispatch" });
  await expect(
    panel.getByRole("heading", { name: "Current dispatch" }),
  ).toBeVisible();
  await expect(panel.getByRole("row")).toHaveCount(ids.length + 1);

  await decide(request, "CLM-1022", "decline", 0);
  await decide(request, "CLM-1023", "approve", 1250);
  await request.post(`/api/claims/CLM-1022/work-periods`, {
    data: {
      run_id: run.run_id,
      started_at: "2026-12-01T10:00:00+00:00",
      finished_at: "2026-12-01T10:00:42+00:00",
    },
  });
  await request.post(`/api/runs/${String(run.run_id)}/finish`);

  await expect(
    panel.getByRole("heading", { name: "Last dispatch" }),
  ).toBeVisible();
  const row = panel.getByRole("row", { name: /CLM-1022/ });
  await expect(row).toContainText("Declined");
  await expect(row).toContainText("42s");
  const summary = panel.getByRole("list", { name: "Summary" });
  await expect(summary).toContainText("declined");
  await expect(summary).toContainText(
    "CLM-1023: $1,250.00 waiting for a handler's sign-off",
  );
});

test("starting a dispatch on the queue page reaches the agent's service with N", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const form = page.getByRole("form", { name: "Start a dispatch" });
  const agents = form.getByRole("spinbutton", { name: /Claim agents at once/ });
  await expect(agents).toHaveValue("3");
  await agents.fill("5");
  await form.getByRole("button", { name: "Start dispatch" }).click();
  await expect(form.getByText("Dispatch started.")).toBeVisible();
  await expect
    .poll(async () => {
      const starts = await request.get(`${AGENT}/starts`);
      return (await starts.json()) as unknown[];
    })
    .toContainEqual({ run: "dispatch", concurrency: 5 });
});
