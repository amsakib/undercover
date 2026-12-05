import { useEffect, useState } from "react";
import {
  api,
  POLL_MS,
  type Evaluation,
  type Grade,
  type ScoredClaim,
} from "./api";
import { DecisionChip } from "./Chip";
import {
  cost,
  duration,
  EVAL_SET_LABELS,
  money,
  RUN_STATUS_LABELS,
} from "./format";
import { MEASURES, measure } from "./measures";

function Answer({ answer }: Readonly<{ answer: ScoredClaim["agent"] }>) {
  return (
    <span className="decision-cell">
      <DecisionChip decision={answer.decision} />
      <span className="mono">{money(answer.payout)}</span>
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
      <td className="num mono">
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
      <td className="num mono">{money(claim.mistake_cost)}</td>
      <td className="num mono">{duration(claim.seconds)}</td>
      <td className="num mono">{cost(claim.cost)}</td>
      <td className="reason">
        {claim.decision?.reasons ?? <span className="muted">None yet</span>}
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

  if (missing && !run)
    return <p className="panel">There is no evaluation {runId}.</p>;
  if (!run) return <p className="panel">Loading the evaluation.</p>;

  return (
    <>
      <div className="page-head">
        <h1>Evaluation {run.run_id}</h1>
        <span className="muted">
          {EVAL_SET_LABELS[run.eval_set]}
          {run.tiny && " (tiny)"} · {run.concurrency} at once · {run.model}{" "}
          {run.reasoning_effort} · {RUN_STATUS_LABELS[run.status]}
        </span>
      </div>
      <p>
        <a href="#/scoreboard">Back to the scoreboard</a>
      </p>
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
