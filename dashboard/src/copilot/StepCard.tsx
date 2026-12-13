import { useEffect, useState } from "react";
import type { ContextFile, CopilotStep, CopilotStepKind } from "../api";
import { duration } from "../format";
import { Icon, type IconName } from "../icons";

const KIND_ICONS: Record<CopilotStepKind, IconName> = {
  claims: "document",
  customers: "customer",
  work: "agent",
  context: "rules",
  memory: "memory",
  action: "action",
};

function took(seconds: number): string {
  return seconds < 10 ? `${seconds.toFixed(1)}s` : duration(seconds);
}

function SecondsSoFar({ since }: Readonly<{ since: string }>) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      clearInterval(timer);
    };
  }, []);
  return <>{duration(Math.max(0, (now - Date.parse(since)) / 1000))}</>;
}

function State({ step }: Readonly<{ step: CopilotStep }>) {
  switch (step.status) {
    case "working":
      return (
        <>
          <span className="spinner" aria-hidden="true" />
          <span className="sr-only">Working, </span>
          <SecondsSoFar since={step.started_at} />
        </>
      );
    case "waiting":
      return <>Waiting for you</>;
    case "done":
      return (
        <>
          <span className="sr-only">Done in </span>
          {took(step.seconds ?? 0)}
        </>
      );
    case "refused":
      return <>Refused</>;
    case "failed":
      return <>Failed</>;
  }
}

/** A result set out to be read: JSON with its lines indented, and anything else,
 * such as JSON cut short, as it is. */
function readable(result: string): string {
  try {
    return JSON.stringify(JSON.parse(result), null, 2);
  } catch {
    return result;
  }
}

function Asked({ step }: Readonly<{ step: CopilotStep }>) {
  const asked = Object.entries(step.arguments);
  if (asked.length === 0) return <p className="muted">Nothing to fill in.</p>;
  return (
    <dl>
      {asked.map(([name, value]) => (
        <div key={name}>
          <dt className="mono">{name}</dt>
          <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Files({ files }: Readonly<{ files: ContextFile[] }>) {
  return (
    <ul className="copilot-files">
      {files.map(({ file, source }) => (
        <li key={file}>
          <span className="mono">{file}</span>{" "}
          <span className="muted">{source.owner}</span>
        </li>
      ))}
    </ul>
  );
}

export function StepCard({ step }: Readonly<{ step: CopilotStep }>) {
  const stopped = step.status === "refused" || step.status === "failed";
  return (
    <li className={`copilot-card card-${step.kind} card-${step.status}`}>
      <details>
        <summary>
          <span className="card-icon">
            <Icon name={KIND_ICONS[step.kind]} />
          </span>
          <span className="card-name mono">
            {step.tool} <span className="card-input">{step.input}</span>
          </span>
          <span className="card-state">
            <State step={step} />
          </span>
          {stopped && <span className="card-reason">{step.result}</span>}
        </summary>
        <h4>What was asked</h4>
        <Asked step={step} />
        <h4>What came back</h4>
        {step.result === null ? (
          <p className="muted">Nothing yet.</p>
        ) : (
          <pre className="card-result">{readable(step.result)}</pre>
        )}
        {step.detail && <Files files={step.detail.files} />}
      </details>
    </li>
  );
}
