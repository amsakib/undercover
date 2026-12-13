import { describe, expect, it } from "vitest";
import type { Claim, Decision, Step } from "./api";
import { operation, timeline } from "./stages";
import { CLAIM } from "./testApi";

const DECISION: Decision = {
  decision: "approve",
  payout: 420,
  reason: "Covered.",
  section: "Section 3. Trip Delay",
  decided_at: at(6.5),
  calculation: [],
  decided_by: "UnderCover Agent, version 1",
  manual_version: "2026.2",
  signed_off_by: null,
  signed_off_at: null,
  hold_reason: null,
};

function at(second: number): string {
  const [whole = "", part] = String(second).split(".");
  const fraction = part ? `.${part}00000` : "";
  return `2026-11-26T10:00:${whole.padStart(2, "0")}${fraction}+00:00`;
}

type Plain =
  | "check"
  | "tool_call"
  | "tool_result"
  | "message"
  | "memory_save"
  | "stopped"
  | "error";

/** Steps a second apart, from a kind and a text each. */
function steps(...given: (readonly [Step["kind"], string])[]): Step[] {
  return given.map(([kind, text], i) => {
    const base = { step_id: i, text, at: at(i) };
    switch (kind) {
      case "lookup":
        return {
          ...base,
          kind,
          detail: {
            lookup: "section",
            subject: text,
            files: [],
            tool: "read_section",
            answer: "{}",
          },
        };
      case "memory_search":
        return {
          ...base,
          kind,
          detail: { memory: "search", query: text, memories: [] },
        };
      case "refusal":
        return { ...base, kind, detail: { by: "the Gateway" } };
      case "sent_back":
        return { ...base, kind, detail: { sent_back_by: "Dana Whitfield" } };
      default:
        return { ...base, kind: kind satisfies Plain, detail: null };
    }
  });
}

function grouped(given: Step[], claim: Claim = CLAIM) {
  const entries = timeline(claim, given);
  const ids = entries.flatMap((e) => e.steps.map((step) => step.step_id));
  expect(ids.toSorted((a, b) => a - b)).toEqual(given.map((s) => s.step_id));
  return entries.map((e) => [e.stage, e.steps.length]);
}

describe("operation", () => {
  it.each([
    ['get_claim {"claim_id": "CLM-1001"}', "get_claim"],
    ['undercover-app___get_claim {"claim_id": "CLM-1001"}', "get_claim"],
    ["undercover-context___read_section: {}", "read_section"],
    ["record_decision: Refused (422)", "record_decision"],
  ])("reads %s as %s", (text, found) => {
    expect(operation(text)).toBe(found);
  });
});

it("groups every kind of step into its stage, with none dropped", () => {
  expect(
    grouped(
      steps(
        ["check", "No instructions."],
        ["message", "Reading the claim."],
        ["tool_call", "get_claim {}"],
        ["tool_result", "get_claim: {}"],
        ["tool_call", "undercover-context___read_section {}"],
        ["lookup", "Claims manual 9"],
        ["tool_call", "search_memory {}"],
        ["memory_search", '"delays": found nothing'],
        ["tool_call", "calculate_payout {}"],
        ["refusal", "calculate_payout: Refused (422)"],
        ["tool_call", "calculate_payout {}"],
        ["tool_result", "calculate_payout: {}"],
        ["tool_call", "record_decision {}"],
        ["tool_result", "record_decision: {}"],
        ["message", "Paid the approved payout."],
        ["memory_save", "Claim CLM-1001 under trip_delay."],
        ["error", "The model timed out."],
        ["message", "Trying again."],
        ["stopped", "Stopped by Dana Whitfield"],
        ["sent_back", "Look at the receipt."],
        ["tool_call", "a_new_tool {}"],
      ),
    ),
  ).toEqual([
    ["check", 1],
    ["claim", 3],
    ["rules", 2],
    ["memory", 2],
    ["calculate", 1],
    ["refused", 1],
    ["calculate", 2],
    ["decide", 3],
    ["saved", 1],
    ["problem", 1],
    ["other", 1],
    ["stopped", 1],
    ["sent_back", 1],
    ["other", 1],
  ]);
});

it("gives a return to an earlier stage an entry of its own", () => {
  expect(
    grouped(
      steps(
        ["lookup", "Claims manual 9"],
        ["tool_call", "get_policy {}"],
        ["tool_result", "get_policy: {}"],
        ["lookup", "Claims manual 14"],
      ),
    ),
  ).toEqual([
    ["rules", 1],
    ["claim", 2],
    ["rules", 1],
  ]);
});

it("puts the answers to calls made together with their calls", () => {
  expect(
    grouped(
      steps(
        ["tool_call", "get_claim {}"],
        ["tool_call", "get_policy {}"],
        ["tool_call", "read_section {}"],
        ["tool_result", "get_claim: {}"],
        ["tool_result", "get_policy: {}"],
        ["lookup", "Claims manual 9"],
        ["lookup", "Claims manual 14"],
      ),
    ),
  ).toEqual([
    ["claim", 4],
    ["rules", 3],
  ]);
});

it("adds the decision, the sign-off and the payment from the claim's record", () => {
  const given = steps(
    ["tool_call", "record_decision {}"],
    ["tool_result", "record_decision: {}"],
    ["message", "Waiting for a handler's sign-off."],
    ["memory_save", "Claim CLM-1001 under trip_delay."],
  ).map((step, i) => ({ ...step, at: at([6, 7, 8, 12][i]) }));
  const entries = timeline(
    {
      ...CLAIM,
      decision: { ...DECISION, signed_off_by: "HND-01", signed_off_at: at(10) },
      payment: {
        amount: 420,
        paid_by: "Dana Whitfield",
        paid_at: at(11),
        signed_off_by: "HND-01",
        signed_off_at: at(10),
      },
    },
    given,
  );
  expect(entries.map((e) => [e.stage, e.steps.length])).toEqual([
    ["decide", 3],
    ["signed_off", 0],
    ["paid", 0],
    ["saved", 1],
  ]);
  expect(entries[0].record).toMatchObject({ decision: { payout: 420 } });
  expect(entries[1].record).toMatchObject({ by: "Dana Whitfield" });
  expect(entries[2].at).toBe(at(11));
});

it("keeps both decisions of a claim sent back and decided again", () => {
  const given = steps(
    ["tool_call", "record_decision {}"],
    ["tool_result", "record_decision: {}"],
    ["sent_back", "Look at the receipt."],
    ["message", "Deciding the claim again with the handler's note."],
    ["tool_call", "record_decision {}"],
    ["tool_result", "record_decision: {}"],
  );
  const entries = timeline(
    {
      ...CLAIM,
      decision: { ...DECISION, payout: 210, decided_at: at(4.5) },
      sent_back: [
        {
          sent_back_id: 1,
          decision: { ...DECISION, decided_at: at(0.5) },
          note: "Look at the receipt.",
          sent_back_by: "HND-01",
          sent_back_by_name: "Dana Whitfield",
          sent_back_at: at(2),
        },
      ],
    },
    given,
  );
  expect(entries.map((e) => [e.stage, e.steps.length])).toEqual([
    ["decide", 2],
    ["sent_back", 1],
    ["decide", 3],
  ]);
  expect(entries[0].record).toMatchObject({ decision: { payout: 420 } });
  expect(entries[2].record).toMatchObject({ decision: { payout: 210 } });
});

it("carries on after a stop where it was", () => {
  expect(
    grouped(
      steps(
        ["lookup", "Claims manual 9"],
        ["stopped", "Stopped by Dana Whitfield"],
        ["lookup", "Claims manual 14"],
      ),
    ),
  ).toEqual([
    ["rules", 1],
    ["stopped", 1],
    ["rules", 1],
  ]);
});

it("flags the check only when it sent the claim to a handler", () => {
  const given = steps(["check", "Instructions found."]);
  const referred = (decided_by: string): Claim => ({
    ...CLAIM,
    decision: { ...DECISION, decision: "refer", payout: 0, decided_by },
  });
  const flagged = (claim: Claim) => timeline(claim, given)[0].flagged;
  expect(flagged(referred("Security check"))).toBe(true);
  expect(flagged(referred("UnderCover Agent, version 1"))).toBe(false);
  expect(flagged(CLAIM)).toBe(false);
});
