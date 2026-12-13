import type { ContextFile, Step } from "./api";
import { date } from "./format";

interface FileUsed {
  source: ContextFile["source"];
  subjects: string[];
}

/** Everything the agent looked up in the context layer, once each, by file. */
function byFile(steps: Step[]): Map<string, FileUsed> {
  const found = new Map<string, FileUsed>();
  for (const step of steps) {
    if (step.kind !== "lookup") continue;
    for (const { file, source } of step.detail.files) {
      const used = found.get(file) ?? { source, subjects: [] };
      if (!used.subjects.includes(step.text)) used.subjects.push(step.text);
      found.set(file, used);
    }
  }
  return found;
}

export function ContextUsed({ steps }: Readonly<{ steps: Step[] }>) {
  const files = [...byFile(steps)];
  return (
    <section className="panel">
      <h2>Context used</h2>
      {files.length === 0 ? (
        <p className="muted">
          The agent has not looked anything up in the context layer yet.
        </p>
      ) : (
        files.map(([file, { source, subjects }]) => (
          <section className="context-file" key={file} aria-label={file}>
            <h3 className="mono">{file}</h3>
            <p className="muted">
              {source.system} · {source.owner} · reviewed{" "}
              {date(source.reviewed)}
            </p>
            <ul className="reads">
              {subjects.map((subject) => (
                <li key={subject}>{subject}</li>
              ))}
            </ul>
          </section>
        ))
      )}
    </section>
  );
}
