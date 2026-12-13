import type { ClaimRow, Status } from "./api";

const STATUS_TABS = {
  awaiting_signoff: "needs_you",
  needs_handler: "needs_you",
  in_progress: "working",
  waiting: "waiting",
  decided: "decided",
  sent_back: "sent_back",
  stopped: "stopped",
} as const satisfies Record<Status, string>;

export type ClaimTab = (typeof STATUS_TABS)[Status] | "referred";

/** The one tab a claim is in, besides All. */
export function tabOf(claim: Pick<ClaimRow, "status" | "decision">): ClaimTab {
  if (claim.status === "decided" && claim.decision?.decision === "refer")
    return "referred";
  return STATUS_TABS[claim.status];
}

/** The tabs in order, with those that show only when a claim is in them last. */
export const CLAIM_TABS: { tab: ClaimTab; label: string; always: boolean }[] = [
  { tab: "needs_you", label: "Needs you", always: true },
  { tab: "working", label: "Working", always: true },
  { tab: "waiting", label: "Waiting", always: true },
  { tab: "decided", label: "Decided", always: true },
  { tab: "referred", label: "Referred", always: false },
  { tab: "sent_back", label: "Sent back", always: false },
  { tab: "stopped", label: "Stopped", always: false },
];
