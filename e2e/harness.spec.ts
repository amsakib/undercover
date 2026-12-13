import { expect, type APIRequestContext } from "@playwright/test";
import { claimRow, DANA, signIn, test } from "./helpers";

async function release(request: APIRequestContext, claimId: string) {
  await request.post(`/api/claims/${claimId}/start`, {
    data: { thread_id: `${claimId}-e2e` },
  });
  await request.post(`/api/claims/${claimId}/release`, {
    data: { reason: "The model timed out." },
  });
}

const MANUAL = {
  file: "claims_manual.md",
  source: {
    system: "The claims manual, version 2026.2",
    owner: "Claims operations",
    reviewed: "2026-10-01",
  },
};

test("a claim shows what the agent looked up, by file", async ({
  page,
  agent,
}) => {
  await agent.post("/api/claims/CLM-1010/start", {
    data: { thread_id: "CLM-1010-e2e" },
  });
  for (const text of [
    "Claims manual 9. Repeat claims",
    "Claims manual 14. Decision records",
    "Claims manual 9. Repeat claims",
  ]) {
    await agent.post("/api/claims/CLM-1010/steps", {
      data: {
        kind: "lookup",
        text,
        detail: {
          lookup: "section",
          subject: text,
          files: [MANUAL],
          tool: "read_section",
          answer: "{}",
        },
      },
    });
  }
  await signIn(page, DANA, "/#/claims/CLM-1010");
  await page.getByRole("heading", { name: "Sources" }).click();
  const panel = page.getByRole("region", { name: "claims_manual.md" });
  await expect(panel.getByRole("listitem")).toHaveText([
    "Claims manual 9. Repeat claims",
    "Claims manual 14. Decision records",
  ]);
  await expect(panel).toContainText("Claims operations");
  await page.getByText("Checked the rules").click();
  await expect(page.getByText(/\d Looked up$/)).toHaveCount(3);
});

test("a claim that fails twice is left for a handler", async ({
  page,
  agent,
}) => {
  await release(agent, "CLM-1011");
  await release(agent, "CLM-1011");
  await signIn(page, DANA, "/");
  await expect(claimRow(page, "CLM-1011")).toContainText("Left for a handler");
  await page.getByRole("link", { name: "Review CLM-1011" }).click();
  await expect(page.getByText("Failed 2 times")).toBeVisible();
  await expect(page.getByText("The model timed out.").first()).toBeVisible();
});
