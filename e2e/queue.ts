import type { Page } from "@playwright/test";

export function queue(page: Page) {
  return page.getByRole("table", { name: "Claims queue" });
}
