import { expect, it } from "vitest";
import type { Decision, Status } from "./api";
import { CLAIM_TABS, tabOf } from "./claimTabs";

const made = (decision: Decision["decision"]) => ({ decision, payout: 0 });

it.each<[Status, Decision["decision"] | null, string]>([
  ["waiting", null, "waiting"],
  ["in_progress", null, "working"],
  ["in_progress", "approve", "working"],
  ["awaiting_signoff", "approve", "needs_you"],
  ["needs_handler", null, "needs_you"],
  ["sent_back", null, "sent_back"],
  ["stopped", null, "stopped"],
  ["decided", "approve", "decided"],
  ["decided", "decline", "decided"],
  ["decided", "refer", "referred"],
])("puts a claim that is %s with the decision %s under %s", (...row) => {
  const [status, decision, tab] = row;
  const claim = { status, decision: decision && made(decision) };
  expect(tabOf(claim)).toBe(tab);
  expect(CLAIM_TABS.filter((t) => t.tab === tab)).toHaveLength(1);
});
