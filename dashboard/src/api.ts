import { accessToken, longAccessToken } from "./auth";

export type Status =
  | "waiting"
  | "in_progress"
  | "awaiting_signoff"
  | "sent_back"
  | "stopped"
  | "decided"
  | "needs_handler";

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

export interface CalculationLine {
  step: string;
  amount: number;
}

export interface Decision {
  decision: "approve" | "decline" | "refer";
  payout: number;
  calculation: CalculationLine[];
  section: string;
  reason: string;
  decided_by: string;
  decided_at: string;
  manual_version: string;
  signed_off_by: string | null;
  signed_off_at: string | null;
  hold_reason: string | null;
}

/** A decision a handler sent back to the agent, with their note. */
export interface SentBackDecision {
  sent_back_id: number;
  decision: Decision;
  note: string;
  sent_back_by: string;
  sent_back_by_name: string | null;
  sent_back_at: string;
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
  /** A handler has stopped the agent's work on it, and the agent hasn't let go yet. */
  stopping: boolean;
  decision: Decision | null;
  payment: Payment | null;
  sent_back: SentBackDecision[];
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

export interface ContextFile {
  file: string;
  source: { system: string; owner: string; reviewed: string };
}

/** A lookup in the context layer: what was looked up and the files it came
 * from. */
export interface Lookup {
  lookup:
    | "term"
    | "plan"
    | "claim_rules"
    | "fields"
    | "reference_search"
    | "document_search"
    | "section";
  subject: string;
  files: ContextFile[];
  tool: string;
  answer: string;
}

export interface MemorySearch {
  memory: "search";
  query: string;
  memories: string[];
}

interface StepBase {
  step_id: number;
  text: string;
  at: string;
}

export type Step =
  | (StepBase & { kind: "lookup"; detail: Lookup })
  | (StepBase & { kind: "memory_search"; detail: MemorySearch })
  | (StepBase & { kind: "refusal"; detail: { by: string } })
  | (StepBase & { kind: "sent_back"; detail: { sent_back_by: string } })
  | (StepBase & {
      kind:
        | "check"
        | "tool_call"
        | "tool_result"
        | "message"
        | "memory_save"
        | "stopped"
        | "error";
      detail: null;
    });

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  email: string;
  can_approve_over_limit: boolean;
  approval_refused: string | null;
}

export type RunStatus = "running" | "finished" | "stopped";

export interface RunClaim {
  claim_id: string;
  status: Status;
  stopping: boolean;
  decision: Pick<Decision, "decision" | "payout" | "section" | "reason"> | null;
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
  sent_back: string[];
  needs_handler: string[];
  stopped: string[];
  in_progress: string[];
  not_started: string[];
}

interface RunBase {
  run_id: number;
  concurrency: number;
  status: RunStatus;
  model: string;
  reasoning_effort: string;
  started_at: string;
  finished_at: string | null;
  stop_reason: string | null;
  cost: number;
  seconds: number;
  summary: RunSummary;
}

export interface Run extends RunBase {
  stopping: boolean;
  /** Its claims that are left to work, which a resume would take. */
  unfinished: string[];
  claims: RunClaim[];
}

export type EvalSet = "evaluation" | "held_out";

interface Answer {
  decision: Decision["decision"];
  payout: number;
}

export interface Grade {
  score: number;
  letter: "F" | "C" | "B" | "A";
  same_grounds: number;
  same_section: number;
  cost: number;
}

export interface ScoredClaim extends RunClaim {
  copy_of: string;
  agent: Answer;
  handler: Answer & { reason: string; reference: string };
  right: boolean;
  mistake_cost: number;
  grade: Grade | null;
}

export interface Measures {
  decision_accuracy: number;
  accuracy: number;
  cost_of_mistakes: number;
  straight_through: number;
  grade: number | null;
  cost_per_claim: number;
  judge_cost: number;
  seconds_per_claim: number;
  run_seconds: number;
}

export interface EvaluationRun extends RunBase {
  eval_set: EvalSet;
  tiny: boolean;
  measures: Measures;
}

export interface Evaluation extends EvaluationRun {
  claims: ScoredClaim[];
}

export interface DispatchStart {
  concurrency: number;
  /** The most claims to work, or null for every one. */
  max_claims: number | null;
}

export interface EvaluationStart {
  concurrency: number;
  eval_set: EvalSet;
  tiny: boolean;
}

export interface RunSettings {
  max_concurrency: number;
  default_concurrency: number;
  default_max_claims: number;
}

export interface DiffLine {
  kind: "same" | "added" | "removed" | "folded";
  text: string;
}

export type VersionStatus = "current" | "kept" | "rolled_back" | "tried";

export interface SetScores {
  runs: number;
  measures: Measures | null;
}

export interface Version {
  version: number;
  instructions: string;
  model: string;
  reasoning_effort: string;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  created_at: string;
  round_id: number | null;
  status: VersionStatus;
}

export interface VersionRow extends Version {
  scores: Record<EvalSet, SetScores>;
}

export interface Configuration {
  current: number;
  versions: VersionRow[];
}

export interface VersionDetail extends Version {
  before: { model: string; reasoning_effort: string } | null;
  diff: DiffLine[];
}

export type MeasureName =
  "accuracy" | "grade" | "cost_per_claim" | "seconds_per_claim";

export interface PlatformSettings {
  approval_limit: number;
  objectives: { accuracy: number; grade: number };
  noise: Record<MeasureName, number>;
  tolerance: Record<MeasureName, number>;
  spending_limit: number;
  agents_at_once: number;
}

export interface ModelAllowed {
  model: string;
  reasoning_efforts: string[];
  input_price: number;
  output_price: number;
}

export interface SettingsChange {
  changed_by: string;
  changed_by_name: string | null;
  changed_at: string;
  before: PlatformSettings;
  after: PlatformSettings;
}

export interface SettingsRecord {
  settings: PlatformSettings;
  models_allowed: ModelAllowed[];
  changes: SettingsChange[];
}

export type RoundStage =
  | "first_evaluations"
  | "improver_working"
  | "awaiting_change"
  | "evaluating"
  | "verdict"
  | "awaiting_recipe"
  | "finished"
  | "stopped";

export interface ChangeProposal {
  kind: "change";
  instructions: string;
  model: string;
  reasoning_effort: string;
  reason: string;
  before: { model: string; reasoning_effort: string };
  diff: DiffLine[];
}

export interface RecipeProposal {
  kind: "recipe";
  recipe: string;
  reason: string;
  diff: DiffLine[];
}

export interface RoundDecision {
  decision_id: number;
  kind: "change" | "recipe";
  decision: "approved" | "rejected";
  reason: string;
  decided_by: string;
  decided_by_name: string | null;
  decided_at: string;
}

export interface Round {
  round_id: number;
  recipe_version: number;
  settings: PlatformSettings;
  stage: RoundStage;
  progress: number;
  version_tried: number | null;
  reason: string | null;
  before: Measures | null;
  after: Measures | null;
  verdict: "kept" | "rolled_back" | null;
  why: string | null;
  proposal: ChangeProposal | RecipeProposal | null;
  started_by: string;
  started_by_name: string | null;
  started_at: string;
  finished_at: string | null;
  stop_reason: string | null;
  decisions: RoundDecision[];
  cost: number;
  evaluation_sets: EvalSet[];
}

export interface Recipe {
  version: number;
  text: string;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  created_at: string;
  round_id: number | null;
}

export interface RecipeDetail extends Recipe {
  diff: DiffLine[];
}

export type CopilotStepKind =
  "claims" | "customers" | "work" | "context" | "memory" | "action";

/** One tool the Copilot called: what was asked, and what came back. */
export interface CopilotStep {
  step_id: number;
  tool: string;
  kind: CopilotStepKind;
  input: string;
  arguments: Record<string, unknown>;
  status: "working" | "waiting" | "done" | "refused" | "failed";
  result: string | null;
  detail: { files: ContextFile[] } | null;
  started_at: string;
  seconds: number | null;
}

/** The sign-off a turn waits for, as our records have it. */
export interface Confirmation {
  step_id: number;
  claim_id: string;
  customer: string;
  amount: number;
  reason: string;
}

export interface Turn {
  turn_id: number;
  message: string;
  status: "working" | "waiting" | "done" | "failed" | "stopped";
  started_at: string;
  seconds: number;
  answer: string | null;
  reason: string | null;
  model_calls: number;
  cost: number;
  confirmation: Confirmation | null;
  steps: CopilotStep[];
}

export interface ConversationRow {
  conversation_id: string;
  title: string;
  started_at: string;
}

export interface Conversation extends ConversationRow {
  turns: Turn[];
}

export const POLL_MS = 2000;
export const TURN_POLL_MS = 1000;

/** There is nothing at a path, or nothing this handler may see. */
export class NotFound extends Error {}

async function signedIn(
  token = accessToken(),
): Promise<Record<string, string>> {
  const found = await token;
  return found ? { Authorization: `Bearer ${found}` } : {};
}

async function request<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: await signedIn() });
  if (response.status === 404) throw new NotFound(`${path} returned 404`);
  if (!response.ok)
    throw new Error(`${path} returned ${String(response.status)}`);
  return (await response.json()) as T;
}

async function post<T>(
  path: string,
  body: unknown = {},
  token?: Promise<string | null>,
): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await signedIn(token)) },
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

/** Ask the Copilot for a turn's work, with a sign-in that outlasts it. */
function ask(
  path: string,
  body: unknown,
): Promise<{ conversation_id: string }> {
  return post(`/api/conversations${path}`, body, longAccessToken());
}

/** Start some of the agent's work. */
function start(path: string, body: unknown = {}): Promise<{ status: string }> {
  return post(path, body);
}

export const api = {
  conversations: () => request<ConversationRow[]>("/api/conversations"),
  conversation: (id: string) =>
    request<Conversation>(`/api/conversations/${id}`),
  startConversation: (message: string) => ask("/start", { message }),
  sendMessage: (id: string, message: string) =>
    ask(`/${id}/messages`, { message }),
  answerConfirmation: (id: string, stepId: number, confirmed: boolean) =>
    ask(`/${id}/confirmation`, { step_id: stepId, confirmed }),
  latestDispatch: () => request<Run | null>("/api/dispatches/latest"),
  claims: () => request<ClaimRow[]>("/api/claims"),
  claim: (id: string) => request<Claim>(`/api/claims/${id}`),
  policy: (id: string) => request<Policy>(`/api/policies/${id}`),
  steps: (id: string) => request<Step[]>(`/api/claims/${id}/steps`),
  me: () => request<Handler>("/api/me"),
  configuration: () => request<Configuration>("/api/configuration"),
  version: (version: number) =>
    request<VersionDetail>(`/api/configuration/versions/${String(version)}`),
  settings: () => request<SettingsRecord>("/api/settings"),
  changeSettings: (settings: PlatformSettings) =>
    post<SettingsRecord>("/api/settings", settings),
  signOff: (id: string) => post<Claim>(`/api/claims/${id}/sign-off`),
  sendBack: (id: string, note: string) =>
    post<Claim>(`/api/claims/${id}/send-back`, { note }),
  runSettings: () => request<RunSettings>("/api/runs/settings"),
  startDispatch: (body: DispatchStart) => start("/api/dispatches/start", body),
  stopDispatch: (id: number) => post<Run>(`/api/dispatches/${String(id)}/stop`),
  resumeDispatch: (id: number) => start(`/api/dispatches/${String(id)}/resume`),
  stopClaim: (id: string) => post<Claim>(`/api/claims/${id}/stop`),
  resumeClaim: (id: string) => post<Claim>(`/api/claims/${id}/resume`),
  evaluations: () => request<EvaluationRun[]>("/api/evaluations"),
  evaluation: (id: number) =>
    request<Evaluation>(`/api/evaluations/${String(id)}`),
  startEvaluation: (body: EvaluationStart) =>
    start("/api/evaluations/start", body),
  rounds: () => request<Round[]>("/api/rounds"),
  startRound: () => start("/api/rounds/start"),
  stopRound: (id: number) => post<Round>(`/api/rounds/${String(id)}/stop`),
  approve: (id: number) => start(`/api/rounds/${String(id)}/approve`),
  reject: (id: number, reason: string) =>
    start(`/api/rounds/${String(id)}/reject`, { reason }),
  recipes: () => request<Recipe[]>("/api/recipes"),
  recipe: (version: number) =>
    request<RecipeDetail>(`/api/recipes/${String(version)}`),
};
