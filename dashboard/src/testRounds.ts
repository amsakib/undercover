import type { Configuration, Measures, Recipe, Round } from "./api";
import { mockApi } from "./testApi";

export const MEASURES: Measures = {
  decision_accuracy: 0.7,
  accuracy: 0.64,
  cost_of_mistakes: 300,
  straight_through: 0.5,
  grade: 1.8,
  cost_per_claim: 0.004,
  judge_cost: 0.01,
  seconds_per_claim: 12,
  run_seconds: 60,
};

const SETTINGS = {
  approval_limit: 1000,
  objectives: { accuracy: 0.6, grade: 1 },
  noise: {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 0.15,
    seconds_per_claim: 0.15,
  },
  tolerance: {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 1,
    seconds_per_claim: 0.25,
  },
  spending_limit: 0.5,
  agents_at_once: 25,
};

export function round(changes: Partial<Round> = {}): Round {
  return {
    round_id: 1,
    recipe_version: 1,
    settings: SETTINGS,
    stage: "first_evaluations",
    progress: 1,
    version_tried: null,
    reason: null,
    before: null,
    after: null,
    verdict: null,
    why: null,
    proposal: null,
    started_by: "HND-01",
    started_by_name: "Dana Whitfield",
    started_at: "2026-12-05T10:00:00+00:00",
    finished_at: null,
    stop_reason: null,
    decisions: [],
    cost: 0.1234,
    evaluation_sets: ["evaluation", "held_out", "held_out"],
    ...changes,
  };
}

export const CHANGE = round({
  stage: "awaiting_change",
  proposal: {
    kind: "change",
    instructions: "New instructions",
    model: "openai/gpt-6-luna",
    reasoning_effort: "medium",
    reason: "Spell out the waiting periods.",
    before: { model: "openai/gpt-6-luna", reasoning_effort: "low" },
    diff: [
      { kind: "same", text: "## Your goal" },
      { kind: "added", text: "Check every receipt." },
      { kind: "removed", text: "Be quick." },
    ],
  },
});

export function versionRow(
  version: number,
  status: Configuration["versions"][number]["status"],
  accuracy: number,
) {
  return {
    version,
    instructions: "Instructions",
    model: "openai/gpt-6-luna",
    reasoning_effort: "low",
    reason: version === 1 ? "The first version" : "A change",
    proposed_by: version === 1 ? "UnderCover" : "UnderCover Improver",
    approved_by: version === 1 ? null : "HND-01",
    approved_by_name: version === 1 ? null : "Dana Whitfield",
    approved_at: version === 1 ? null : "2026-12-05T10:30:00+00:00",
    created_at: "2026-12-05T10:30:00+00:00",
    round_id: version === 1 ? null : 1,
    status,
    scores: {
      evaluation: { runs: 1, measures: { ...MEASURES, accuracy } },
      held_out: { runs: 2, measures: { ...MEASURES, accuracy } },
    },
  };
}

export const CONFIGURATION: Configuration = {
  current: 2,
  versions: [
    versionRow(3, "rolled_back", 0.6),
    versionRow(2, "current", 0.76),
    versionRow(1, "kept", 0.64),
  ],
};

export const RECIPES: Recipe[] = [
  {
    version: 2,
    text: "## Recipe 2",
    reason: "Smaller steps.",
    proposed_by: "UnderCover Improver",
    approved_by: "HND-01",
    approved_by_name: "Dana Whitfield",
    approved_at: "2026-12-05T11:00:00+00:00",
    created_at: "2026-12-05T11:00:00+00:00",
    round_id: 1,
  },
  {
    version: 1,
    text: "## Recipe 1",
    reason: "The team's recipe from the lab",
    proposed_by: "UnderCover",
    approved_by: null,
    approved_by_name: null,
    approved_at: null,
    created_at: "2026-12-05T09:00:00+00:00",
    round_id: null,
  },
];

export function routes(rounds: Round[], extra: Record<string, unknown> = {}) {
  return mockApi({
    "GET /api/rounds": rounds,
    "GET /api/configuration": CONFIGURATION,
    "GET /api/recipes": RECIPES,
    ...extra,
  });
}
