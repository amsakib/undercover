import { expect, test, type APIRequestContext } from "@playwright/test";
import { DANA, queue, signIn } from "./helpers";

async function release(request: APIRequestContext, claimId: string) {
  await request.post(`/api/claims/${claimId}/start`, {
    data: { thread_id: `${claimId}-e2e` },
  });
  await request.post(`/api/claims/${claimId}/release`, {
    data: { reason: "The model timed out." },
  });
}

test("a claim shows the sections the agent read", async ({ page, request }) => {
  await request.post("/api/claims/CLM-1010/start", {
    data: { thread_id: "CLM-1010-e2e" },
  });
  for (const text of [
    "Claims manual 9. Repeat claims",
    "Policy wording 3. Trip Delay",
  ]) {
    await request.post("/api/claims/CLM-1010/steps", {
      data: { kind: "read", text },
    });
  }
  await signIn(page, DANA, "/#/claims/CLM-1010");
  const panel = page
    .getByRole("heading", { name: "What the agent read" })
    .locator("..");
  await expect(panel.getByRole("listitem")).toHaveText([
    "Claims manual 9. Repeat claims",
    "Policy wording 3. Trip Delay",
  ]);
});

test("a claim that fails twice is left for a handler", async ({
  page,
  request,
}) => {
  await release(request, "CLM-1011");
  await release(request, "CLM-1011");
  await signIn(page, DANA, "/");
  await expect(
    queue(page).getByRole("row", { name: /CLM-1011/ }),
  ).toContainText("Left for a handler");
  await queue(page).getByRole("link", { name: "CLM-1011" }).click();
  await expect(page.getByText("Failed 2 times")).toBeVisible();
  await expect(page.getByText("The model timed out.").first()).toBeVisible();
});
