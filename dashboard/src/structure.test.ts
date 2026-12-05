import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

it("calls the backend only from api.ts", () => {
  const dir = import.meta.dirname;
  const sources = readdirSync(dir).filter(
    (name) =>
      /\.tsx?$/.test(name) && !name.includes(".test.") && name !== "api.ts",
  );
  expect(sources).toContain("QueuePage.tsx");
  for (const name of sources) {
    const text = readFileSync(join(dir, name), "utf-8");
    expect(text, name).not.toMatch(/fetch\(|["`]\/api\//);
  }
});

it("reaches Supabase only from auth.ts", () => {
  const dir = import.meta.dirname;
  for (const name of readdirSync(dir).filter((n) => /\.tsx?$/.test(n))) {
    const text = readFileSync(join(dir, name), "utf-8");
    if (name !== "auth.ts")
      expect(text, name).not.toMatch(/@supabase\/supabase-js/);
  }
});

function sources(): [string, string][] {
  const dir = import.meta.dirname;
  return readdirSync(dir)
    .filter((n) => /\.tsx?$/.test(n) && !n.includes(".test."))
    .map((n) => [n, readFileSync(join(dir, n), "utf-8")]);
}

it("never asks with the browser's own confirm", () => {
  for (const [name, text] of sources())
    expect(text, name).not.toMatch(/\bconfirm\(/);
});

it("confirms every action that changes the agent or a setting", () => {
  const changes =
    /api\s*\.(changeSettings|startRound|stopRound|approve|reject)\(/;
  const found = sources().filter(([, text]) => changes.test(text));
  expect(
    found.map(([name]) => name).sort((a, b) => a.localeCompare(b)),
  ).toEqual(["ImprovementPage.tsx", "RoundPanel.tsx", "SettingsPage.tsx"]);
  for (const [name, text] of found)
    expect(text, name).toMatch(/<ConfirmDialog/);
});
