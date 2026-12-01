import type { Measures } from "./api";
import { cost, duration, money, percent } from "./format";

export const MEASURES: { key: keyof Measures; label: string }[] = [
  { key: "decision_accuracy", label: "Decision accuracy" },
  { key: "accuracy", label: "Accuracy" },
  { key: "cost_of_mistakes", label: "Cost of mistakes" },
  { key: "straight_through", label: "Straight through" },
  { key: "cost_per_claim", label: "Model cost per claim" },
  { key: "seconds_per_claim", label: "Time per claim" },
  { key: "run_seconds", label: "Run time" },
];

export function measure(measures: Measures, key: keyof Measures): string {
  const value = measures[key];
  if (key === "cost_of_mistakes") return money(value);
  if (key === "cost_per_claim") return cost(value);
  if (key === "seconds_per_claim" || key === "run_seconds")
    return duration(value);
  return percent(value);
}
