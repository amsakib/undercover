import { render } from "@testing-library/react";
import { createElement, type ReactElement } from "react";
import { vi } from "vitest";
import type { Claim, ClaimRow, Handler, Policy, Run } from "./api";
import { HandlerContext } from "./handler";

export const DANA: Handler = {
  handler_id: "HND-01",
  name: "Dana Whitfield",
  role: "Senior Claims Handler",
  email: "dana.whitfield@undercover.example",
  can_approve_over_limit: true,
  approval_refused: null,
};

export const MARCUS: Handler = {
  handler_id: "HND-02",
  name: "Marcus Oyelaran",
  role: "Claims Handler",
  email: "marcus.oyelaran@undercover.example",
  can_approve_over_limit: false,
  approval_refused:
    "Only a handler who can sign off payouts over the limit can do this",
};

export function renderAs(handler: Handler, ui: ReactElement) {
  return render(createElement(HandlerContext, { value: handler }, ui));
}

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
  stopping: false,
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
  stopping: false,
  decision: null,
  payment: null,
  sent_back: [],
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

/** Play a window this many pixels wide. */
export function windowWidth(pixels: number) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: pixels >= Number(/min-width: (\d+)px/.exec(query)?.[1]),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
}

/** jsdom has no dialogs, so play their opening and closing. */
export function playDialogs() {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
}

/** jsdom doesn't scroll, so record what is scrolled to. */
export function playScrolling() {
  const scrolled = vi.fn();
  Element.prototype.scrollIntoView = scrolled;
  return scrolled;
}

/** An answer held back until the test gives it, or refuses it. */
export function heldBack<T = unknown>() {
  let resolve: (answer: T) => void = () => undefined;
  let reject: (reason: Error) => void = () => undefined;
  const promise = new Promise<T>((given, refused) => {
    resolve = given;
    reject = refused;
  });
  return { promise, resolve, reject };
}

export type Routes = Record<string, unknown>;

export const SETTINGS = {
  max_concurrency: 25,
  default_concurrency: 3,
  default_max_claims: 5,
};

const DEFAULTS: Routes = { "GET /api/runs/settings": SETTINGS };

/** Answer each request with its route's value. A promise holds the answer back until
 * it settles, and a refusal is a promise that rejects. */
export function mockApi(routes: Routes) {
  const fetchMock = vi.fn((input: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${input}`;
    const found = key in routes ? routes : DEFAULTS;
    if (!(key in found))
      return Promise.resolve(new Response("{}", { status: 404 }));
    return Promise.resolve(found[key]).then(
      (answer) => new Response(JSON.stringify(answer)),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const RUN: Run = {
  run_id: 1,
  concurrency: 3,
  status: "running",
  stopping: false,
  unfinished: ["CLM-1002", "CLM-1003"],
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  started_at: "2026-12-01T10:00:00+00:00",
  finished_at: null,
  stop_reason: null,
  claims: [
    {
      claim_id: "CLM-1001",
      status: "decided",
      stopping: false,
      decision: {
        decision: "approve",
        payout: 420,
        reason: "Covered.",
        section: "Section 3",
      },
      started_at: "2026-12-01T10:00:01+00:00",
      finished_at: "2026-12-01T10:00:41+00:00",
      working_since: null,
      seconds: 40,
      cost: 0.0123,
    },
    {
      claim_id: "CLM-1002",
      status: "in_progress",
      stopping: false,
      decision: null,
      started_at: null,
      finished_at: null,
      working_since: "2026-12-01T10:00:02+00:00",
      seconds: 0,
      cost: 0,
    },
    {
      claim_id: "CLM-1003",
      status: "waiting",
      stopping: false,
      decision: null,
      started_at: null,
      finished_at: null,
      working_since: null,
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
    sent_back: [],
    needs_handler: [],
    stopped: [],
    in_progress: ["CLM-1002"],
    not_started: ["CLM-1003"],
  },
};
