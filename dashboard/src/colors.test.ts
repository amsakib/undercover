import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const CSS = readFileSync(join(import.meta.dirname, "styles.css"), "utf-8");

/** The variables a rule sets, such as --ink, by name. */
function variables(selector: string): Record<string, string> {
  const start = CSS.indexOf(`${selector} {`);
  const rule = CSS.slice(start, CSS.indexOf("}", start));
  return Object.fromEntries(
    rule
      .split("\n")
      .filter((line) => line.startsWith("  --"))
      .map((line) => line.trim().replace(";", "").split(": ")),
  ) as Record<string, string>;
}

const LIGHT = variables(":root");
const DARK = { ...LIGHT, ...variables(':root[data-theme="dark"]') };

/** A color's six digits, following a variable that names another. */
function hex(theme: Record<string, string>, name: string): string {
  const value = theme[name];
  const other = /^var\((.+)\)$/.exec(value);
  return other ? hex(theme, other[1]) : value;
}

function luminance(color: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((i) => Number.parseInt(color.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(one: string, other: string): number {
  const [light, dark] = [luminance(one), luminance(other)].sort(
    (a, b) => b - a,
  );
  return (light + 0.05) / (dark + 0.05);
}

const SURFACES = ["--page", "--panel", "--subtle"];
const TONES = ["blue", "amber", "green", "red", "grey"];

const PAIRS: [string, string][] = [
  ...TONES.flatMap((tone): [string, string][] => [
    [`--${tone}-text`, `--${tone}-tint`],
    [`--${tone}-text`, "--panel"],
  ]),
  ...["--ink", "--muted", "--link"].flatMap((text) =>
    SURFACES.map((surface): [string, string] => [text, surface]),
  ),
  ["--midnight", "--sea-green"],
];

it.each([
  ["light", LIGHT],
  ["dark", DARK],
])("every text is easy to read on its background in %s", (_, theme) => {
  for (const [text, background] of PAIRS)
    expect(
      contrast(hex(theme, text), hex(theme, background)),
      `${text} on ${background}`,
    ).toBeGreaterThanOrEqual(4.5);
});

it("white is easy to read on a button that can't be undone", () => {
  expect(contrast("#ffffff", LIGHT["--raspberry-dark"])).toBeGreaterThanOrEqual(
    4.5,
  );
});
