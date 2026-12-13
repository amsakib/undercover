import type { Claim, Decision, Payment, Step } from "./api";

export type Stage =
  | "check"
  | "claim"
  | "rules"
  | "memory"
  | "calculate"
  | "decide"
  | "refused"
  | "stopped"
  | "problem"
  | "sent_back"
  | "signed_off"
  | "paid"
  | "saved"
  | "other";

/** What the claim's record adds to the agent's own steps. */
type ClaimRecord =
  | { stage: "decide"; at: string; decision: Decision }
  | { stage: "signed_off"; at: string; by: string }
  | { stage: "paid"; at: string; payment: Payment };

/** Steps that follow each other in one stage, with what the claim's record says. */
export interface Entry {
  stage: Stage;
  at: string;
  steps: Step[];
  record: ClaimRecord | null;
  /** The security check sent this claim to a handler. */
  flagged: boolean;
}

const SECURITY_CHECK = "Security check";

const TOOL_STAGES: Record<string, Stage> = {
  get_claim: "claim",
  get_policy: "claim",
  get_claim_history: "claim",
  lookup_term: "rules",
  describe_fields: "rules",
  get_plan: "rules",
  get_claim_rules: "rules",
  search_reference_data: "rules",
  search_documents: "rules",
  read_section: "rules",
  search_memory: "memory",
  calculate_payout: "calculate",
  record_decision: "decide",
};

/** The stages a message from the agent can be part of. */
const WITH_MESSAGES: Stage[] = [
  "claim",
  "rules",
  "memory",
  "calculate",
  "decide",
  "signed_off",
  "paid",
  "other",
];

/** The operation a tool step names first, without the Gateway's prefix. */
export function operation(text: string): string {
  const tool = /^[^\s:({]+/.exec(text)?.[0] ?? "";
  return tool.slice(tool.lastIndexOf("___") + 1).replace(/^_+/, "");
}

function toolStage(text: string): Stage {
  return TOOL_STAGES[operation(text)] ?? "other";
}

const KIND_STAGES: Record<
  Exclude<Step["kind"], "tool_call" | "tool_result" | "message">,
  Stage
> = {
  check: "check",
  lookup: "rules",
  memory_search: "memory",
  memory_save: "saved",
  refusal: "refused",
  error: "problem",
  sent_back: "sent_back",
  stopped: "stopped",
};

/** A step's stage. A message belongs to the call it comes with, or else to the
 * stage it came in. */
function stageOf(step: Step, next: Step | undefined, last?: Entry): Stage {
  if (step.kind === "tool_call" || step.kind === "tool_result")
    return toolStage(step.text);
  if (step.kind !== "message") return KIND_STAGES[step.kind];
  if (next?.kind === "tool_call") return toolStage(next.text);
  return last && WITH_MESSAGES.includes(last.stage) ? last.stage : "other";
}

const AGENT = "UnderCover Agent";

/** Who signed a payout off, by name when their sign-off paid it. */
export function signedOffBy({ decision, payment }: Claim): string | null {
  if (!decision?.signed_off_by) return null;
  return payment && payment.paid_by !== AGENT
    ? payment.paid_by
    : decision.signed_off_by;
}

function records(claim: Claim): ClaimRecord[] {
  const { decision, payment, sent_back } = claim;
  const decisions = sent_back.map((sent) => sent.decision);
  if (decision) decisions.push(decision);
  const found: ClaimRecord[] = decisions.map((made) => ({
    stage: "decide",
    at: made.decided_at,
    decision: made,
  }));
  const by = signedOffBy(claim);
  if (by && decision?.signed_off_at)
    found.push({ stage: "signed_off", at: decision.signed_off_at, by });
  if (payment) found.push({ stage: "paid", at: payment.paid_at, payment });
  return found;
}

const ANSWERS: Step["kind"][] = ["tool_result", "lookup", "memory_search"];

/** Entries in order, as steps and records are added to them. */
class Entries {
  readonly list: Entry[] = [];
  private readonly unanswered = new Map<Entry, number>();

  addRecord(record: ClaimRecord) {
    const last = this.list.at(-1);
    if (last?.stage === record.stage && !last.record) last.record = record;
    else this.start(record.stage, record.at, record);
  }

  addStep(step: Step, next: Step | undefined) {
    const last = this.list.at(-1);
    const stage = stageOf(step, next, last);
    const asked = ANSWERS.includes(step.kind)
      ? this.list.findLast((e) => e.stage === stage && this.unanswered.get(e))
      : undefined;
    const entry =
      asked ?? (last?.stage === stage ? last : this.start(stage, step.at));
    entry.steps.push(step);
    const calls = this.unanswered.get(entry) ?? 0;
    if (step.kind === "tool_call") this.unanswered.set(entry, calls + 1);
    if (asked) this.unanswered.set(entry, calls - 1);
  }

  private start(stage: Stage, at: string, record: ClaimRecord | null = null) {
    const entry = { stage, at, steps: [], record, flagged: false };
    this.list.push(entry);
    return entry;
  }
}

function checkDecided(entry: Entry | undefined): boolean {
  return (
    entry?.record?.stage === "decide" &&
    entry.record.decision.decided_by === SECURITY_CHECK
  );
}

/** A claim's steps and records in order, grouped into the stages of its work. The
 * answers to calls made together join the entry that made them. */
export function timeline(claim: Claim, steps: Step[]): Entry[] {
  const entries = new Entries();
  const left = records(claim).sort((a, b) => (a.at < b.at ? -1 : 1));
  steps.forEach((step, i) => {
    while (left.length > 0 && left[0].at < step.at)
      left.splice(0, 1).forEach((record) => {
        entries.addRecord(record);
      });
    entries.addStep(step, steps[i + 1]);
  });
  left.forEach((record) => {
    entries.addRecord(record);
  });
  return entries.list.map((entry, i, list) => ({
    ...entry,
    flagged: entry.stage === "check" && checkDecided(list[i + 1]),
  }));
}
