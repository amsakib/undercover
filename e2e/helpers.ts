import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const AGENT = "http://127.0.0.1:8003";

export function queue(page: Page) {
  return page.getByRole("table", { name: "Claims queue" });
}

export async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  await request.post(`/api/claims/${claimId}/start`, {
    data: { thread_id: `${claimId}-e2e` },
  });
  await request.post(`/api/claims/${claimId}/steps`, {
    data: { kind: "message", text: `Working on ${claimId}.` },
  });
  const response = await request.post(`/api/claims/${claimId}/decision`, {
    data: {
      decision,
      payout,
      reasons: `Reasons for ${claimId}.`,
      policy_section: "Section 5. Baggage and Personal Effects",
    },
  });
  expect(response.ok()).toBe(true);
}
