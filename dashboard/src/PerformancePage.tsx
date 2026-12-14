import { useCallback, useEffect, useState } from "react";
import {
  api,
  POLL_MS,
  type EvalSet,
  type EvaluationRun,
  type Measures,
} from "./api";
import { EVAL_SET_LABELS } from "./format";
import { ModelName } from "./ModelFigures";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { StartDialog } from "./StartDialog";
import { RunBadge } from "./StatusBadge";
import { MeasureCards, MeasuresSkeleton } from "./MeasureCards";
import { measure, previousRun } from "./measures";
import "./performance.css";
import { useStart } from "./useStart";

function StartEvaluation({
  onStarted,
}: Readonly<{ onStarted: () => Promise<void> }>) {
  const start = useStart(api.startEvaluation, onStarted);
  const [evalSet, setEvalSet] = useState<EvalSet>("evaluation");
  const [tiny, setTiny] = useState(false);
  return (
    <StartDialog
      start={start}
      button="New evaluation"
      title="Start an evaluation"
      confirm="Start evaluation"
      body={(concurrency) => ({ concurrency, eval_set: evalSet, tiny })}
    >
      <label className="field">
        <span>Set</span>
        <select
          value={evalSet}
          onChange={(event) => {
            setEvalSet(event.target.value as EvalSet);
          }}
        >
          {Object.entries(EVAL_SET_LABELS).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label>
        <input
          type="checkbox"
          checked={tiny}
          onChange={(event) => {
            setTiny(event.target.checked);
          }}
        />{" "}
        Only its five tiny claims
      </label>
    </StartDialog>
  );
}

function setName(run: EvaluationRun): string {
  return `${EVAL_SET_LABELS[run.eval_set]}${run.tiny ? " (tiny)" : ""}`;
}

/** The latest finished evaluation, against the one before it on the same claims. */
function Latest({ runs }: Readonly<{ runs: EvaluationRun[] }>) {
  const finished = runs.filter((run) => run.status === "finished");
  const run = finished.toSorted((a, b) => b.run_id - a.run_id).at(0);
  if (!run) return null;
  const before = previousRun(run, runs);
  return (
    <section className="panel" aria-label="Latest evaluation">
      <div className="panel-head">
        <h2>
          <a href={`#/performance/${String(run.run_id)}`}>
            Evaluation {run.run_id}
          </a>
        </h2>
        <span className="muted">
          {setName(run)}
          {before
            ? `, compared with evaluation ${String(before.run_id)}`
            : ", the first to finish on these claims"}
        </span>
      </div>
      <MeasureCards measures={run.measures} before={before?.measures} />
    </section>
  );
}

const COLUMNS: { key: keyof Measures; label: string }[] = [
  { key: "accuracy", label: "Accuracy" },
  { key: "straight_through", label: "Straight through" },
  { key: "cost_of_mistakes", label: "Cost of mistakes" },
  { key: "grade", label: "Grade" },
  { key: "cost_per_claim", label: "Cost per claim" },
  { key: "seconds_per_claim", label: "Time per claim" },
];

function EvaluationRow({ run }: Readonly<{ run: EvaluationRun }>) {
  return (
    <tr>
      <td className="nowrap">
        <a href={`#/performance/${String(run.run_id)}`}>
          Evaluation {run.run_id}
        </a>
        <div className="muted small">{setName(run)}</div>
      </td>
      <td>
        <ModelName id={run.model} />
        <div className="muted small">{run.reasoning_effort} effort</div>
      </td>
      <td>
        <RunBadge status={run.status} />
      </td>
      {COLUMNS.map(({ key }) => (
        <td key={key} className="num">
          {measure(run.measures, key)}
        </td>
      ))}
    </tr>
  );
}

function Evaluations({ runs }: Readonly<{ runs: EvaluationRun[] }>) {
  return (
    <div className="table-wrap">
      <table className="evaluations" aria-label="Evaluations">
        <thead>
          <tr>
            <th>Evaluation</th>
            <th>Model</th>
            <th>Status</th>
            {COLUMNS.map(({ key, label }) => (
              <th key={key} className="num">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <EvaluationRow key={run.run_id} run={run} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PerformancePage() {
  const [runs, setRuns] = useState<EvaluationRun[] | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(
    () =>
      api
        .evaluations()
        .then((found) => {
          setRuns(found);
          setError(false);
        })
        .catch(() => {
          setError(true);
        }),
    [],
  );

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [load]);

  return (
    <>
      <PageHeader
        title="Performance"
        purpose="The agent against the handlers: each evaluation works a labelled set and scores the agent's decisions and explanations."
      >
        <StartEvaluation onStarted={load} />
      </PageHeader>
      {error && (
        <PageState>
          The backend is not responding. Check that it is running. The page
          tries again every few seconds.
        </PageState>
      )}
      {!runs && !error && (
        <MeasuresSkeleton label="Loading the evaluations" table="Evaluations" />
      )}
      {runs && <Latest runs={runs} />}
      {runs && (
        <section className="panel" aria-label="Evaluations">
          <h2>Evaluations</h2>
          {runs.length === 0 && (
            <p className="muted">
              No evaluation has run yet. Start one to see how the agent does
              against the handlers.
            </p>
          )}
          {runs.length > 0 && <Evaluations runs={runs} />}
        </section>
      )}
    </>
  );
}
