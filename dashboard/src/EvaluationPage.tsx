import { useEffect, useState } from "react";
import {
  api,
  POLL_MS,
  type Evaluation,
  type Grade,
  type ScoredClaim,
} from "./api";
import { ModelCost } from "./ModelFigures";
import "./performance.css";
import { PageHeader } from "./PageHeader";
import { DecisionBadge, RunBadge } from "./StatusBadge";
import { StopReason } from "./StopReason";
import { duration, EVAL_SET_LABELS, modelName, money } from "./format";
import { MEASURES, measure } from "./measures";

function Answer({ answer }: Readonly<{ answer: ScoredClaim["agent"] }>) {
  return (
    <span className="decision-cell">
      <DecisionBadge decision={answer.decision} />
      <span className="figure">{money(answer.payout)}</span>
    </span>
  );
}

const yesNo = (probability: number) => (probability >= 0.5 ? "Yes" : "No");

function JudgeCells({ grade }: Readonly<{ grade: Grade | null }>) {
  if (!grade)
    return (
      <td colSpan={3} className="muted">
        Not graded
      </td>
    );
  return (
    <>
      <td className="num">
        <strong>{grade.letter}</strong> {grade.score.toFixed(2)}
      </td>
      <td>{yesNo(grade.same_grounds)}</td>
      <td>{yesNo(grade.same_section)}</td>
    </>
  );
}

function ClaimRow({ claim }: Readonly<{ claim: ScoredClaim }>) {
  return (
    <tr className={claim.right ? undefined : "miss"}>
      <td>
        <a className="mono" href={`#/claims/${claim.claim_id}`}>
          {claim.claim_id}
        </a>
      </td>
      <td>
        <Answer answer={claim.handler} />
      </td>
      <td>
        <Answer answer={claim.agent} />
        {!claim.decision && <span className="muted"> undecided</span>}
      </td>
      <td>
        {claim.right ? "Right" : <strong className="miss-label">Miss</strong>}
      </td>
      <td className="num">{money(claim.mistake_cost)}</td>
      <td className="num">{duration(claim.seconds)}</td>
      <td className="num">
        <ModelCost amount={claim.cost} />
      </td>
      <td className="reason">
        {claim.decision?.reason ?? <span className="muted">None yet</span>}
      </td>
      <JudgeCells grade={claim.grade} />
    </tr>
  );
}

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
          <section className="panel">
            <p>There is no evaluation {runId}.</p>
            <a href="#/scoreboard">Back to the scoreboard</a>
          </section>
        ) : (
          <p className="panel muted">Loading the evaluation.</p>
        )}
      </>
    );

  return (
    <>
      <a href="#/scoreboard">Back to the scoreboard</a>
      <PageHeader
        title={`Evaluation ${String(run.run_id)}`}
        purpose={`${EVAL_SET_LABELS[run.eval_set]}${run.tiny ? " (tiny)" : ""} · ${String(run.concurrency)} at once · ${modelName(run.model)} ${run.reasoning_effort}`}
      >
        <RunBadge status={run.status} />
      </PageHeader>
      <StopReason run={run} />
      <ul className="kpis" aria-label="Measures">
        {MEASURES.map(({ key, label }) => (
          <li key={key} className="kpi">
            <span className="kpi-value">{measure(run.measures, key)}</span>
            <span className="kpi-label">{label}</span>
          </li>
        ))}
      </ul>
      <section className="panel">
        <h2>Claims</h2>
        <div className="table-wrap">
          <table aria-label="Evaluation claims">
            <thead>
              <tr>
                <th>Claim</th>
                <th>Handler</th>
                <th>Agent</th>
                <th>Result</th>
                <th className="num">Cost of mistake</th>
                <th className="num">Time</th>
                <th className="num">Model cost</th>
                <th>Agent&apos;s reasons</th>
                <th className="num">Grade</th>
                <th>Same grounds</th>
                <th>Same section</th>
              </tr>
            </thead>
            <tbody>
              {run.claims.map((claim) => (
                <ClaimRow key={claim.claim_id} claim={claim} />
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
