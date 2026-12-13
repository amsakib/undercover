import { useEffect, useState } from "react";
import { api, POLL_MS, type Evaluation } from "./api";
import { EVAL_SET_LABELS, modelName } from "./format";
import { MeasureCards } from "./MeasureCards";
import { measure, OTHER_MEASURES } from "./measures";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import "./performance.css";
import { ScoredClaims } from "./ScoredClaims";
import { RunBadge } from "./StatusBadge";
import { StopReason } from "./StopReason";

export function EvaluationPage({ runId }: Readonly<{ runId: number }>) {
  const [run, setRun] = useState<Evaluation | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    const load = () => {
      api
        .evaluation(runId)
        .then(setRun)
        .catch(() => {
          setMissing(true);
        });
    };
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [runId]);

  if (!run)
    return (
      <>
        <PageHeader
          title={`Evaluation ${String(runId)}`}
          purpose="One evaluation's measures, and each claim beside the handler's answer."
        />
        {missing ? (
          <PageState kind="problem">
            There is no evaluation {runId}.{" "}
            <a href="#/performance">Back to performance</a>
          </PageState>
        ) : (
          <PageState kind="loading">Loading the evaluation.</PageState>
        )}
      </>
    );

  return (
    <>
      <a href="#/performance">Back to performance</a>
      <PageHeader
        title={`Evaluation ${String(run.run_id)}`}
        purpose={`${EVAL_SET_LABELS[run.eval_set]}${run.tiny ? " (tiny)" : ""} · ${String(run.concurrency)} at once · ${modelName(run.model)} ${run.reasoning_effort}`}
      >
        <RunBadge status={run.status} />
      </PageHeader>
      <StopReason run={run} />
      <section className="panel" aria-label="Scores">
        <MeasureCards measures={run.measures} />
        <ul className="other-measures" aria-label="Other measures">
          {OTHER_MEASURES.map(({ key, label }) => (
            <li key={key}>
              {label} <strong>{measure(run.measures, key)}</strong>
            </li>
          ))}
        </ul>
      </section>
      <ScoredClaims claims={run.claims} />
    </>
  );
}
