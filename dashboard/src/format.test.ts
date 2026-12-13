import { expect, it } from "vitest";
import { cost, date, modelName } from "./format";

it("writes a date as a month, a day and a year", () => {
  expect(date("2026-07-20")).toBe("Jul 20, 2026");
});

it.each([
  [0, "$0.00"],
  [0.0042, "under $0.01"],
  [0.01, "$0.01"],
  [1.256, "$1.26"],
])("writes a model cost of %d as %s", (amount, shown) => {
  expect(cost(amount)).toBe(shown);
});

it.each([
  ["openai/gpt-6-luna", "gpt-6-luna"],
  ["gpt-6-luna", "gpt-6-luna"],
])("writes the model %s as %s", (id, shown) => {
  expect(modelName(id)).toBe(shown);
});
