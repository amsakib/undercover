import { accessToken, longAccessToken } from "./auth";
import type {
  Claim,
  ClaimRow,
  ClaimWork,
  Configuration,
  Conversation,
  ConversationRow,
  Customer,
  DispatchStart,
  Evaluation,
  EvaluationRun,
  EvaluationStart,
  Handler,
  PlatformSettings,
  Policy,
  Recipe,
  RecipeDetail,
  Round,
  Run,
  RunSettings,
  SettingsRecord,
  Step,
  VersionDetail,
} from "./records";

export type * from "./records";

/** What a page has of something it reads once it has the rest. */
export type Read<T> = T | "loading" | "failed";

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
  customer: (id: string) => request<Customer>(`/api/customers/${id}`),
  claimWork: (id: string) => request<ClaimWork>(`/api/claims/${id}/work`),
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
