import type { Round, RoundStage } from "./api";

export interface RoundStep {
  label: string;
  state: "done" | "here" | "ahead";
  /** What is going on in the step the round has got to. */
  note: string;
}

const LABELS = ["Evaluate", "Propose", "Your approval", "Verdict"];

const AT: Record<Exclude<RoundStage, "stopped">, number> = {
  first_evaluations: 0,
  improver_working: 1,
  awaiting_change: 2,
  evaluating: 3,
  verdict: 3,
  awaiting_recipe: LABELS.length,
  finished: LABELS.length,
};

const NOTES: Partial<Record<RoundStage, string>> = {
  improver_working: "The improver is working",
  awaiting_change: "Waiting for a handler",
  verdict: "Working it out",
};

function note({ stage, progress, evaluation_sets }: Round): string {
  if (stage === "first_evaluations" || stage === "evaluating")
    return `Evaluation ${String(progress)} of ${String(evaluation_sets.length)}`;
  return NOTES[stage] ?? "";
}

/** The four steps of a round. The improver's recipe comes after all of them, once
 * there is a verdict. */
export function roundSteps(round: Round): RoundStep[] {
  const at =
    round.stage === "stopped" || round.verdict !== null
      ? LABELS.length
      : AT[round.stage];
  return LABELS.map((label, i) => {
    if (i === at) return { label, state: "here", note: note(round) };
    return { label, state: i < at ? "done" : "ahead", note: "" };
  });
}
