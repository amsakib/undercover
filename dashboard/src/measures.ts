import type { EvaluationRun, Measures } from "./api";
import { cost, duration, money, percent } from "./format";

interface MeasureInfo {
  key: keyof Measures;
  label: string;
}

/** The five measures that say how well the agent does. */
export const MAIN_MEASURES: MeasureInfo[] = [
  { key: "accuracy", label: "Accuracy" },
  { key: "straight_through", label: "Straight through" },
  { key: "cost_of_mistakes", label: "Cost of mistakes" },
  { key: "grade", label: "Explanation grade" },
  { key: "cost_per_claim", label: "Model cost per claim" },
];

export const OTHER_MEASURES: MeasureInfo[] = [
  { key: "decision_accuracy", label: "Decision accuracy" },
  { key: "seconds_per_claim", label: "Time per claim" },
  { key: "run_seconds", label: "Run time" },
  { key: "judge_cost", label: "Judge cost" },
];

const HIGHER_IS_BETTER: (keyof Measures)[] = [
  "accuracy",
  "decision_accuracy",
  "straight_through",
  "grade",
];

export function grade(score: number | null | undefined): string {
  return score === null || score === undefined
    ? "Not graded"
    : `${score.toFixed(2)} of 3`;
}

export function measure(measures: Measures, key: keyof Measures): string {
  if (key === "grade") return grade(measures.grade);
  const value = measures[key];
  if (key === "cost_of_mistakes") return money(value);
  if (key === "cost_per_claim" || key === "judge_cost") return cost(value);
  if (key === "seconds_per_claim" || key === "run_seconds")
    return duration(value);
  return percent(value);
}

/** The last evaluation to finish before this one, on the same set and size. */
export function previousRun(
  run: EvaluationRun,
  runs: EvaluationRun[],
): EvaluationRun | undefined {
  return runs
    .filter(
      (other) =>
        other.status === "finished" &&
        other.run_id < run.run_id &&
        other.eval_set === run.eval_set &&
        other.tiny === run.tiny,
    )
    .sort((a, b) => b.run_id - a.run_id)
    .at(0);
}

export interface Change {
  text: string;
  /** Null when nothing changed. */
  better: boolean | null;
}

function signed(amount: number, size: string): string {
  return `${amount > 0 ? "+" : "−"}${size}`;
}

function changeText(key: keyof Measures, was: number, by: number): string {
  const size = Math.abs(by);
  switch (key) {
    case "grade":
      return signed(by, size.toFixed(2));
    case "cost_of_mistakes":
      return signed(by, money(size));
    case "cost_per_claim":
    case "judge_cost":
    case "seconds_per_claim":
    case "run_seconds":
      return was === 0
        ? signed(by, "from nothing")
        : signed(by, percent(size / was));
    default:
      return signed(by, `${String(Math.round(size * 100))} points`);
  }
}

/** How a measure moved between two evaluations, and whether that's for the better.
 * A change too small to show is no change. */
export function change(
  key: keyof Measures,
  now: Measures,
  before: Measures,
): Change | null {
  const [is, was] = [now[key], before[key]];
  if (is === null || was === null) return null;
  const by = is - was;
  const text = changeText(key, was, by);
  if (by === 0 || !/[1-9]/.test(text))
    return { text: "No change", better: null };
  return { text, better: by > 0 === HIGHER_IS_BETTER.includes(key) };
}
