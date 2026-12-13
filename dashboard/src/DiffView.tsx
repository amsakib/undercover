import type { DiffLine } from "./api";
import "./agent.css";

const SIGNS: Record<DiffLine["kind"], string> = {
  same: " ",
  added: "+",
  removed: "-",
  folded: "…",
};

const NAMES: Record<DiffLine["kind"], string> = {
  same: "Unchanged",
  added: "Added",
  removed: "Removed",
  folded: "Unchanged lines",
};

export function DiffView({
  lines,
  label,
}: Readonly<{ lines: DiffLine[]; label: string }>) {
  if (lines.length === 0)
    return <p className="muted">Nothing changed in the text.</p>;
  const added = lines.filter((l) => l.kind === "added").length;
  const removed = lines.filter((l) => l.kind === "removed").length;
  return (
    <figure className="diff">
      <figcaption className="muted">
        {label}: {added} {added === 1 ? "line" : "lines"} added, {removed}{" "}
        removed
      </figcaption>
      <ol className="diff-lines" aria-label={label}>
        {lines.map((line, i) => (
          <li
            key={`${String(i)}-${line.kind}`}
            className={`diff-${line.kind}`}
            aria-label={`${NAMES[line.kind]}: ${line.text}`}
          >
            <span className="diff-sign" aria-hidden="true">
              {SIGNS[line.kind]}
            </span>
            <span className="diff-text">{line.text || " "}</span>
          </li>
        ))}
      </ol>
    </figure>
  );
}
