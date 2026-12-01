export type Status =
  "waiting" | "in_progress" | "awaiting_signoff" | "decided" | "needs_handler";

interface ClaimBase {
  claim_id: string;
  claim_type: string;
  summary: string;
  submitted_on: string;
  amount_claimed: number;
  status: Status;
  attempts: number;
  thread_id: string | null;
}

export interface ClaimRow extends ClaimBase {
  customer_name: string;
  decision: Pick<Decision, "decision" | "payout"> | null;
}

export interface Item {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Decision {
  decision: "approve" | "decline" | "refer";
  payout: number;
  reasons: string;
  policy_section: string;
  decided_at: string;
  signed_off_by: string | null;
  signed_off_at: string | null;
}

export interface Payment {
  amount: number;
  paid_by: string;
  paid_at: string;
  signed_off_by: string | null;
  signed_off_at: string | null;
}

export interface Claim extends ClaimBase {
  policy_id: string;
  customer_id: string;
  incident_date: string;
  incident_location: string;
  story: string;
  items: Item[];
  documents: ClaimDocument[];
  evaluation_id: number | null;
  decision: Decision | null;
  payment: Payment | null;
}

export interface Policy {
  policy_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
}

export interface Step {
  step_id: number;
  kind: "tool_call" | "tool_result" | "message" | "read" | "error";
  text: string;
  at: string;
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
}

export type RunStatus = "running" | "finished" | "stopped";

export interface RunClaim {
  claim_id: string;
  status: Status;
  decision: Pick<Decision, "decision" | "payout" | "reasons"> | null;
  started_at: string | null;
  finished_at: string | null;
  seconds: number;
  cost: number;
}

export interface RunSummary {
  approved: number;
  declined: number;
  referred: number;
  awaiting_signoff: { claim_id: string; payout: number }[];
  needs_handler: string[];
  in_progress: string[];
}

export interface Run {
  run_id: number;
  kind: "dispatch" | "evaluation";
  concurrency: number;
  status: RunStatus;
  model: string;
  reasoning_effort: string;
  started_at: string;
  finished_at: string | null;
  claims: RunClaim[];
  cost: number;
  seconds: number;
  summary: RunSummary;
}

export type EvalSet = "evaluation" | "held_out";

interface Answer {
  decision: Decision["decision"];
  payout: number;
}

export interface ScoredClaim extends RunClaim {
  copy_of: string;
  agent: Answer;
  handler: Answer & { reason: string };
  right: boolean;
  mistake_cost: number;
}

export interface Measures {
  decision_accuracy: number;
  accuracy: number;
  cost_of_mistakes: number;
  straight_through: number;
  cost_per_claim: number;
  seconds_per_claim: number;
  run_seconds: number;
}

export interface EvaluationRun extends Omit<Run, "claims" | "kind"> {
  kind: "evaluation";
  eval_set: EvalSet;
  tiny: boolean;
  measures: Measures;
}

export interface Evaluation extends EvaluationRun {
  claims: ScoredClaim[];
}

export interface EvaluationStart {
  concurrency: number;
  eval_set: EvalSet;
  tiny: boolean;
}

export interface RunSettings {
  max_concurrency: number;
  default_concurrency: number;
}

export type InstructionsName = "claim";

export const POLL_MS = 2000;

async function request<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok)
    throw new Error(`${path} returned ${String(response.status)}`);
  return (await response.json()) as T;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const { detail } = (await response.json()) as { detail?: unknown };
    throw new Error(
      typeof detail === "string"
        ? detail
        : `${path} returned ${String(response.status)}`,
    );
  }
  return (await response.json()) as T;
}

export const api = {
  latestDispatch: () => request<Run | null>("/api/dispatches/latest"),
  claims: () => request<ClaimRow[]>("/api/claims"),
  claim: (id: string) => request<Claim>(`/api/claims/${id}`),
  policy: (id: string) => request<Policy>(`/api/policies/${id}`),
  steps: (id: string) => request<Step[]>(`/api/claims/${id}/steps`),
  handlers: () => request<Handler[]>("/api/handlers"),
  instructions: (name: InstructionsName) =>
    request<{ text: string }>(`/api/instructions/${name}`),
  signOff: (id: string, handlerId: string) =>
    post<Claim>(`/api/claims/${id}/sign-off`, { handler_id: handlerId }),
  runSettings: () => request<RunSettings>("/api/runs/settings"),
  startDispatch: (concurrency: number) =>
    post<{ status: string }>("/api/dispatches/start", { concurrency }),
  evaluations: () => request<EvaluationRun[]>("/api/evaluations"),
  evaluation: (id: number) =>
    request<Evaluation>(`/api/evaluations/${String(id)}`),
  startEvaluation: (start: EvaluationStart) =>
    post<{ status: string }>("/api/evaluations/start", start),
};
