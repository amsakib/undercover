import type { Conversation, CopilotStep, Turn } from "../api";

export const ID = "6f1c2a34-0000-4000-8000-000000000001";

export function step(values: Partial<CopilotStep> = {}): CopilotStep {
  return {
    step_id: 1,
    tool: "get_claim",
    kind: "claims",
    input: "CLM-1012",
    arguments: { claim_id: "CLM-1012" },
    status: "done",
    result: '{"claim_id": "CLM-1012"}',
    detail: null,
    started_at: "2026-12-13T10:00:00.000+00:00",
    seconds: 0.4,
    ...values,
  };
}

export function turn(values: Partial<Turn> = {}): Turn {
  return {
    turn_id: 1,
    message: "What needs me today?",
    status: "done",
    started_at: "2026-12-13T10:00:00.000+00:00",
    seconds: 12.3,
    answer: "Nothing does.",
    reason: null,
    model_calls: 3,
    cost: 0.0042,
    confirmation: null,
    steps: [],
    ...values,
  };
}

export function conversation(...turns: Turn[]): Conversation {
  return {
    conversation_id: ID,
    title: "What needs me today?",
    started_at: "2026-12-13T10:00:00+00:00",
    turns,
  };
}
