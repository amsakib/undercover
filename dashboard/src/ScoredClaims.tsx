import { Fragment, useState } from "react";
import type { Grade, ScoredClaim } from "./api";
import { duration, money } from "./format";
import { Icon } from "./icons";
import { ModelCost } from "./ModelFigures";
import { DecisionBadge } from "./StatusBadge";

function Answer({ answer }: Readonly<{ answer: ScoredClaim["agent"] }>) {
  return (
    <span className="decision-cell">
      <DecisionBadge decision={answer.decision} />
      {answer.decision === "approve" && (
        <span className="figure">{money(answer.payout)}</span>
      )}
    </span>
  );
}

const yesNo = (probability: number) => (probability >= 0.5 ? "Yes" : "No");

function GradeFacts({ grade }: Readonly<{ grade: Grade | null }>) {
  if (!grade)
    return (
      <>
        <dt>Grade</dt>
        <dd>Not graded</dd>
      </>
    );
  return (
    <>
      <dt>Grade</dt>
      <dd>
        {grade.letter} {grade.score.toFixed(2)}
      </dd>
      <dt>Same grounds as the handler</dt>
      <dd>{yesNo(grade.same_grounds)}</dd>
      <dt>Same section as the handler</dt>
      <dd>{yesNo(grade.same_section)}</dd>
    </>
  );
}

function Details({ claim }: Readonly<{ claim: ScoredClaim }>) {
  return (
    <dl>
      <dt>Agent&apos;s reason</dt>
      <dd>{claim.decision?.reason ?? "None yet"}</dd>
      <dt>Handler&apos;s reason</dt>
      <dd>{claim.handler.reason}</dd>
      <GradeFacts grade={claim.grade} />
      <dt>Time</dt>
      <dd>{duration(claim.seconds)}</dd>
      <dt>Model cost</dt>
      <dd>
        <ModelCost amount={claim.cost} />
      </dd>
    </dl>
  );
}

function ClaimRow({ claim }: Readonly<{ claim: ScoredClaim }>) {
  const [open, setOpen] = useState(false);
  return (
    <Fragment>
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
        <td className="num">{claim.grade?.letter ?? "Not graded"}</td>
        <td className="num">
          <button
            type="button"
            className="quiet expand"
            aria-expanded={open}
            aria-label={`Details of ${claim.claim_id}`}
            title="Details"
            onClick={() => {
              setOpen(!open);
            }}
          >
            <Icon name="expand" />
          </button>
        </td>
      </tr>
      {open && (
        <tr className="claim-details">
          <td colSpan={7}>
            <Details claim={claim} />
          </td>
        </tr>
      )}
    </Fragment>
  );
}

/** An evaluation's claims beside the handlers' answers, the misses first. */
export function ScoredClaims({ claims }: Readonly<{ claims: ScoredClaim[] }>) {
  const [chosen, setChosen] = useState<"misses" | "all" | null>(null);
  const misses = claims.filter((claim) => !claim.right);
  const showing = chosen ?? (misses.length > 0 ? "misses" : "all");
  const tabs = [
    { key: "misses", label: "Misses", count: misses.length },
    { key: "all", label: "All claims", count: claims.length },
  ] as const;
  const shown = showing === "misses" ? misses : claims;
  return (
    <section className="panel tabbed-panel" aria-label="Claims">
      <div className="tabs" role="group" aria-label="Claims to show">
        {tabs.map(({ key, label, count }) => (
          <button
            key={key}
            type="button"
            aria-pressed={key === showing}
            onClick={() => {
              setChosen(key);
            }}
          >
            {label} <span className="count">{count}</span>
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="muted">The agent got every claim right.</p>
      ) : (
        <div className="table-wrap">
          <table aria-label="Evaluation claims">
            <thead>
              <tr>
                <th>Claim</th>
                <th>Handler</th>
                <th>Agent</th>
                <th>Result</th>
                <th className="num">Cost of mistake</th>
                <th className="num">Grade</th>
                <th>
                  <span className="sr-only">Details</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((claim) => (
                <ClaimRow key={claim.claim_id} claim={claim} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
