import { useCallback, useEffect, useState } from "react";
import { api, POLL_MS, type EvalSet, type EvaluationRun } from "./api";
import { EVAL_SET_LABELS } from "./format";
import { ModelName } from "./ModelFigures";
import { PageHeader } from "./PageHeader";
import { StartDialog } from "./StartDialog";
import { RunBadge } from "./StatusBadge";
import { MEASURES, measure } from "./measures";
import { useStart } from "./useStart";

function StartEvaluation({ onStarted }: Readonly<{ onStarted: () => void }>) {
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

function EvaluationRow({ run }: Readonly<{ run: EvaluationRun }>) {
  return (
    <tr>
      <td className="nowrap">
        <a href={`#/performance/${String(run.run_id)}`}>
          Evaluation {run.run_id}
        </a>
      </td>
      <td className="nowrap">
        {EVAL_SET_LABELS[run.eval_set]}
        {run.tiny && " (tiny)"}
      </td>
      <td className="num">{run.concurrency}</td>
      <td>
        <ModelName id={run.model} />{" "}
        <span className="muted">{run.reasoning_effort}</span>
      </td>
      <td>
        <RunBadge status={run.status} />
      </td>
      {MEASURES.map(({ key }) => (
        <td key={key} className="num">
          {measure(run.measures, key)}
        </td>
      ))}
    </tr>
  );
}

export function PerformancePage() {
  const [runs, setRuns] = useState<EvaluationRun[] | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    api
      .evaluations()
      .then((found) => {
        setRuns(found);
        setError(false);
      })
      .catch(() => {
        setError(true);
      });
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, POLL_MS);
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
      <section className="panel" aria-label="Evaluations">
        <h2>Evaluations</h2>
        {error && !runs && (
          <p className="error">The backend is not responding.</p>
        )}
        {runs?.length === 0 && (
          <p className="muted">No evaluation has run yet.</p>
        )}
        {runs && runs.length > 0 && (
          <div className="table-wrap">
            <table aria-label="Evaluations">
              <thead>
                <tr>
                  <th>Evaluation</th>
                  <th>Set</th>
                  <th className="num">N</th>
                  <th>Model</th>
                  <th>Status</th>
                  {MEASURES.map(({ key, label }) => (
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
        )}
      </section>
    </>
  );
}
