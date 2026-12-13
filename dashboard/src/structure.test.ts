import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

/** Every source file under src/, by its path there, with its text. */
function sources(): [string, string][] {
  const dir = import.meta.dirname;
  return readdirSync(dir, { encoding: "utf-8", recursive: true })
    .filter((n) => /\.tsx?$/.test(n) && !n.includes(".test."))
    .map((n) => [n, readFileSync(join(dir, n), "utf-8")]);
}

it("calls the backend only from api.ts", () => {
  const found = sources().filter(([name]) => name !== "api.ts");
  const names = found.map(([name]) => name);
  expect(names).toContain("ClaimsPage.tsx");
  expect(names).toContain(join("copilot", "Sidebar.tsx"));
  for (const [name, text] of found)
    expect(text, name).not.toMatch(/fetch\(|["`]\/api\//);
});

it("reaches Supabase only from auth.ts", () => {
  for (const [name, text] of sources())
    if (name !== "auth.ts")
      expect(text, name).not.toMatch(/@supabase\/supabase-js/);
});

it("takes icons from Lucide only in icons.tsx", () => {
  for (const [name, text] of sources())
    if (name !== "icons.tsx") expect(text, name).not.toMatch(/lucide-react/);
});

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
