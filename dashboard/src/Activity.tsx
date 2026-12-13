import type { Step } from "./api";

const KIND_LABELS: Record<
  Exclude<Step["kind"], "refusal" | "sent_back">,
  string
> = {
  check: "Security check",
  message: "Agent",
  tool_call: "Tool call",
  tool_result: "Result",
  lookup: "Looked up",
  memory_search: "Searched memory",
  memory_save: "Saved to memory",
  stopped: "Stopped",
  error: "Problem",
};

function time(at: string): string {
  return new Date(at).toLocaleTimeString("en-US", { hour12: false });
}

function kindLabel(step: Step): string {
  if (step.kind === "refusal") return `Refused by ${step.detail.by}`;
  if (step.kind === "sent_back")
    return `Sent back by ${step.detail.sent_back_by}`;
  return KIND_LABELS[step.kind];
}

function Result({ text }: Readonly<{ text: string }>) {
  const [name = "", ...rest] = text.split(": ");
  return (
    <details>
      <summary className="mono">{name}</summary>
      <p className="mono result">{rest.join(": ")}</p>
    </details>
  );
}

function StepText({ step }: Readonly<{ step: Step }>) {
  switch (step.kind) {
    case "tool_call":
      return <p className="mono">{step.text}</p>;
    case "tool_result":
      return <Result text={step.text} />;
    case "lookup": {
      const files = step.detail.files.map((f) => f.file).join(", ");
      return (
        <details>
          <summary>
            {step.text}{" "}
            <span className="muted">
              {files ? `from ${files}` : "found nothing"}
            </span>
          </summary>
          <p className="mono result">{step.detail.answer}</p>
        </details>
      );
    }
    case "memory_search":
      return (
        <>
          <p>{step.text}</p>
          {step.detail.memories.length > 0 && (
            <ul className="memories">
              {step.detail.memories.map((memory) => (
                <li key={memory}>{memory}</li>
              ))}
            </ul>
          )}
        </>
      );
    case "memory_save":
      return <p className="saved">{step.text}</p>;
    default:
      return <p>{step.text}</p>;
  }
}

export function Activity({
  steps,
  working,
}: Readonly<{ steps: Step[]; working: boolean }>) {
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Agent activity</h2>
        {working && <span className="muted">Working</span>}
      </div>
      {steps.length === 0 ? (
        <p className="muted">The agent has not worked on this claim yet.</p>
      ) : (
        <ol className="steps">
          {steps.map((step) => (
            <li key={step.step_id} className={`step step-${step.kind}`}>
              <span className="step-meta">
                <span className="figure">{time(step.at)}</span>{" "}
                {kindLabel(step)}
              </span>
              <StepText step={step} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
