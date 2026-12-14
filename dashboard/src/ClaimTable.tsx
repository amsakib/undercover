import type { ClaimRow, RunClaim } from "./api";
import { label, money } from "./format";
import { ClaimTypeIcon } from "./icons";
import { WorkTime } from "./RunningTime";
import { ClaimBadge, DecisionBadge } from "./StatusBadge";
import { ClaimStopResume } from "./StopResume";

const TO_REVIEW: ClaimRow["status"][] = ["awaiting_signoff", "needs_handler"];

function Row({
  claim,
  work,
  onAsked,
}: Readonly<{
  claim: ClaimRow;
  work: RunClaim | undefined;
  onAsked: () => Promise<void>;
}>) {
  const page = `#/claims/${claim.claim_id}`;
  const { decision } = claim;
  return (
    <tr>
      <td>
        <div className="claim-cell">
          <span className="claim-type">
            <ClaimTypeIcon type={claim.claim_type} />
          </span>
          <div>
            <a className="claim-link" href={page}>
              {claim.summary}
            </a>
            <div className="muted small">
              {claim.customer_name} · {label(claim.claim_type)} ·{" "}
              <span className="mono">{claim.claim_id}</span>
            </div>
          </div>
        </div>
      </td>
      <td className="num">{money(claim.amount_claimed)}</td>
      <td>
        <ClaimBadge status={claim.status} />
      </td>
      <td className="decision">
        {decision && <DecisionBadge decision={decision.decision} />}
        {decision?.decision === "approve" && (
          <div className="figure small">{money(decision.payout)}</div>
        )}
      </td>
      <td className="num time">
        {work && (work.working_since ?? work.started_at) && (
          <WorkTime work={work} />
        )}
      </td>
      <td className="action">
        {TO_REVIEW.includes(claim.status) && (
          <a
            className="button"
            href={page}
            aria-label={`Review ${claim.claim_id}`}
          >
            Review
          </a>
        )}
        <ClaimStopResume claim={claim} onAsked={onAsked} />
      </td>
    </tr>
  );
}

/** Claims in the order given, with the time of those in the latest dispatch. */
export function ClaimTable({
  claims,
  worked,
  onAsked,
}: Readonly<{
  claims: ClaimRow[];
  worked: RunClaim[];
  onAsked: () => Promise<void>;
}>) {
  const work = new Map(worked.map((claim) => [claim.claim_id, claim]));
  return (
    <div className="table-wrap">
      <table className="claims" aria-label="Claims">
        <thead>
          <tr>
            <th>Claim</th>
            <th className="num">Claimed</th>
            <th>Status</th>
            <th>Decision</th>
            <th className="num">Time</th>
            <th>
              <span className="sr-only">Action</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <Row
              key={claim.claim_id}
              claim={claim}
              work={work.get(claim.claim_id)}
              onAsked={onAsked}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}
