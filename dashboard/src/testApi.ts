import { vi } from "vitest";
import type { Claim, ClaimRow, Policy, Run } from "./api";

const BASE = {
  claim_id: "CLM-1001",
  claim_type: "trip_delay",
  summary: "Flight home canceled",
  submitted_on: "2026-06-24",
  amount_claimed: 420,
  status: "waiting",
  attempts: 0,
  thread_id: null,
} as const;

export const ROW: ClaimRow = {
  ...BASE,
  customer_name: "Maya Patel",
  decision: null,
};

export const CLAIM: Claim = {
  ...BASE,
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  story: "My flight home from Rome was canceled.",
  items: [
    { description: "Airport hotel", category: "accommodation", amount: 420 },
  ],
  documents: [
    { name: "Hotel receipt", type: "receipt", content: "Total paid: $420.00." },
  ],
  evaluation_id: null,
  decision: null,
  payment: null,
};

export const POLICY: Policy = {
  policy_id: "POL-2001",
  plan: "premium",
  add_ons: [],
  purchased_on: "2026-04-22",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
};

export type Routes = Record<string, unknown>;

export const SETTINGS = { max_concurrency: 25, default_concurrency: 3 };

const DEFAULTS: Routes = { "GET /api/runs/settings": SETTINGS };

export function mockApi(routes: Routes) {
  const fetchMock = vi.fn((input: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${input}`;
    const found = key in routes ? routes : DEFAULTS;
    if (!(key in found))
      return Promise.resolve(new Response("{}", { status: 404 }));
    return Promise.resolve(new Response(JSON.stringify(found[key])));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const RUN: Run = {
  run_id: 1,
  kind: "dispatch",
  concurrency: 3,
  status: "running",
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  started_at: "2026-12-01T10:00:00+00:00",
  finished_at: null,
  claims: [
    {
      claim_id: "CLM-1001",
      status: "decided",
      decision: { decision: "approve", payout: 420, reasons: "Covered." },
      started_at: "2026-12-01T10:00:01+00:00",
      finished_at: "2026-12-01T10:00:41+00:00",
      seconds: 40,
      cost: 0.0123,
    },
    {
      claim_id: "CLM-1002",
      status: "in_progress",
      decision: null,
      started_at: "2026-12-01T10:00:02+00:00",
      finished_at: null,
      seconds: 0,
      cost: 0,
    },
    {
      claim_id: "CLM-1003",
      status: "waiting",
      decision: null,
      started_at: null,
      finished_at: null,
      seconds: 0,
      cost: 0,
    },
  ],
  cost: 0.0123,
  seconds: 95,
  summary: {
    approved: 1,
    declined: 0,
    referred: 0,
    awaiting_signoff: [],
    needs_handler: [],
    in_progress: ["CLM-1002", "CLM-1003"],
  },
};
