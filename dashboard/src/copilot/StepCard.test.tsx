import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { CopilotStep, CopilotStepKind } from "../api";
import { StepCard } from "./StepCard";
import { step } from "./testTurns";

beforeEach(() => {
  vi.useFakeTimers({ now: new Date("2026-12-13T10:00:05.000Z") });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function card(values: Partial<CopilotStep> = {}) {
  render(<StepCard step={step(values)} />);
  return screen.getAllByRole("listitem")[0];
}

it("shows the tool, its main input and the time it took", () => {
  const shown = card();
  expect(shown.querySelector(".card-name")?.textContent).toBe(
    "get_claim CLM-1012",
  );
  expect(shown.querySelector(".card-state")?.textContent).toBe("Done in 0.4s");
  expect(shown.querySelector("details")?.open).toBe(false);
});

it("shows a longer time in minutes", () => {
  expect(card({ seconds: 185 }).textContent).toContain("3m 5s");
});

it("counts the seconds while it works", () => {
  const shown = card({ status: "working", result: null, seconds: null });
  const state = shown.querySelector(".card-state");
  expect(state?.textContent).toBe("Working, 5s");
  expect(state?.querySelector(".spinner")).not.toBeNull();
  act(() => {
    vi.advanceTimersByTime(3000);
  });
  expect(state?.textContent).toBe("Working, 8s");
  expect(shown.textContent).toContain("Nothing yet.");
});

it.each([
  ["refused", "Refused"],
  ["failed", "Failed"],
] as const)("a %s step shows its reason", (status, word) => {
  const shown = card({ status, result: "A dispatch is running" });
  expect(shown.querySelector(".card-state")?.textContent).toBe(word);
  expect(shown.querySelector(".card-reason")?.textContent).toBe(
    "A dispatch is running",
  );
});

it("says when it waits for the handler", () => {
  expect(card({ status: "waiting" }).textContent).toContain("Waiting for you");
});

it("has an icon of its own for each kind, and actions stand out", () => {
  const kinds: CopilotStepKind[] = [
    "claims",
    "customers",
    "context",
    "work",
    "memory",
    "action",
  ];
  const icons = kinds.map((kind) => {
    const shown = card({ kind });
    expect(shown.className).toContain(`card-${kind}`);
    const icon = shown.querySelector("svg")?.innerHTML;
    cleanup();
    return icon;
  });
  expect(new Set(icons).size).toBe(kinds.length);
});

it("opens to what was asked and what came back, with a lookup's file", () => {
  const shown = card({
    kind: "context",
    arguments: { term: "unattended", number: 5 },
    result: '{"sections":[5]}',
    detail: {
      files: [
        {
          file: "data/knowledge/glossary.json",
          source: {
            system: "Claims glossary",
            owner: "Claims operations",
            reviewed: "2026-05-12",
          },
        },
      ],
    },
  });
  expect(shown.querySelector("dl")?.textContent).toBe("termunattendednumber5");
  expect(shown.querySelector("pre")?.textContent).toBe(
    '{\n  "sections": [\n    5\n  ]\n}',
  );
  expect(shown.textContent).toContain(
    "data/knowledge/glossary.json Claims operations",
  );
});

it("shows a result cut short, and a call with nothing to fill in", () => {
  const shown = card({ arguments: {}, result: '{"claims": [{"cla...' });
  expect(shown.querySelector("pre")?.textContent).toBe('{"claims": [{"cla...');
  expect(shown.textContent).toContain("Nothing to fill in.");
});
