import { useState } from "react";
import { api, type Round, type RoundStage } from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { DiffView } from "./DiffView";
import { ModelName } from "./ModelFigures";
import { useHandler } from "./handler";

const STEPS: { stages: RoundStage[]; label: string; counted?: boolean }[] = [
  { stages: ["first_evaluations"], label: "First evaluations", counted: true },
  { stages: ["improver_working"], label: "The improver working" },
  { stages: ["awaiting_change"], label: "A change waiting for approval" },
  { stages: ["evaluating"], label: "Evaluations", counted: true },
  { stages: ["verdict"], label: "The verdict" },
  { stages: ["awaiting_recipe"], label: "A recipe waiting for approval" },
  { stages: ["finished", "stopped"], label: "Finished" },
];

function stepLabel(round: Round, step: (typeof STEPS)[number]): string {
  if (step.stages.includes("stopped") && round.stage === "stopped")
    return "Stopped";
  if (!step.counted || !step.stages.includes(round.stage)) return step.label;
  return `${step.label} ${String(round.progress)} of ${String(round.evaluation_sets.length)}`;
}

export function Stepper({ round }: Readonly<{ round: Round }>) {
  const at = STEPS.findIndex((s) => s.stages.includes(round.stage));
  return (
    <ol className="stepper" aria-label="Where the round has got to">
      {STEPS.map((step, i) => {
        let state = "step-ahead";
        if (i < at) state = "step-done";
        if (i === at) state = "step-here";
        return (
          <li
            key={step.label}
            className={state}
            aria-current={i === at ? "step" : undefined}
          >
            {stepLabel(round, step)}
          </li>
        );
      })}
    </ol>
  );
}

function Proposal({ round }: Readonly<{ round: Round }>) {
  const proposal = round.proposal;
  if (!proposal) return null;
  if (proposal.kind === "recipe")
    return (
      <>
        <h3>The improver proposes a new recipe</h3>
        <p>{proposal.reason}</p>
        <DiffView lines={proposal.diff} label="Changes to the recipe" />
      </>
    );
  return (
    <>
      <h3>The improver proposes a new version</h3>
      <p>{proposal.reason}</p>
      <dl>
        <dt>Model</dt>
        <dd>
          <ModelName id={proposal.before.model} /> at{" "}
          {proposal.before.reasoning_effort} → <ModelName id={proposal.model} />{" "}
          at {proposal.reasoning_effort}
        </dd>
      </dl>
      <DiffView lines={proposal.diff} label="Changes to the instructions" />
    </>
  );
}

type Asking = "approve" | "reject" | null;

function Decide({
  round,
  onDone,
}: Readonly<{ round: Round; onDone: () => void }>) {
  const handler = useHandler();
  const [asking, setAsking] = useState<Asking>(null);
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");
  const refused = handler?.approval_refused ?? null;
  const what = round.proposal?.kind === "recipe" ? "recipe" : "version";

  const send = (action: Promise<unknown>) => {
    setAsking(null);
    action
      .then(() => {
        setProblem("");
        setReason("");
        onDone();
      })
      .catch((error: unknown) => {
        setProblem(error instanceof Error ? error.message : String(error));
      });
  };

  return (
    <>
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={refused !== null}
          onClick={() => {
            setAsking("approve");
          }}
        >
          Approve
        </button>
        <button
          type="button"
          disabled={refused !== null}
          onClick={() => {
            setAsking("reject");
          }}
        >
          Reject
        </button>
      </div>
      {refused && <p className="muted">{refused}.</p>}
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <ConfirmDialog
        open={asking === "approve"}
        title={`Approve this ${what}?`}
        confirm="Approve"
        onConfirm={() => {
          send(api.approve(round.round_id));
        }}
        onCancel={() => {
          setAsking(null);
        }}
      >
        {what === "version"
          ? "The improver saves it as a new version, evaluates it three times and keeps it only if the rule says so."
          : "The next round follows the new recipe."}
      </ConfirmDialog>
      <ConfirmDialog
        open={asking === "reject"}
        title={`Reject this ${what}?`}
        confirm="Reject"
        danger
        disabled={reason.trim() === ""}
        onConfirm={() => {
          send(api.reject(round.round_id, reason.trim()));
        }}
        onCancel={() => {
          setAsking(null);
        }}
      >
        <label className="field">
          <span>Why? The improver reads this and may propose again.</span>
          <textarea
            aria-label="Reason"
            rows={3}
            value={reason}
            onChange={(e) => {
              setReason(e.target.value);
            }}
          />
        </label>
      </ConfirmDialog>
    </>
  );
}

export function RoundPanel({
  round,
  onChange,
}: Readonly<{ round: Round; onChange: () => void }>) {
  const waiting =
    round.stage === "awaiting_change" || round.stage === "awaiting_recipe";
  return (
    <section className="panel" aria-label="The open round">
      <div className="panel-head">
        <h2>Round {round.round_id}</h2>
        <span className="muted">
          Started by {round.started_by_name ?? round.started_by}, following
          recipe version {round.recipe_version}
        </span>
      </div>
      <Stepper round={round} />
      {waiting && (
        <>
          <Proposal round={round} />
          <Decide round={round} onDone={onChange} />
        </>
      )}
    </section>
  );
}
