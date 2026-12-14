import type { ReactNode } from "react";
import type { Claim, Decision } from "./api";
import { dateTime, money } from "./format";
import { SignOff } from "./SignOff";
import { DecisionBadge } from "./StatusBadge";
import { signedOffBy } from "./stages";

function Calculation({ decision }: Readonly<{ decision: Decision }>) {
  return (
    <table aria-label="Calculation">
      <tbody>
        {decision.calculation.map((line, i) => (
          <tr key={`${String(i)} ${line.step}`}>
            <td>{line.step}</td>
            <td className="num">{money(line.amount)}</td>
          </tr>
        ))}
        <tr className="total">
          <td>Payout</td>
          <td className="num">{money(decision.payout)}</td>
        </tr>
      </tbody>
    </table>
  );
}

/** A decision's complete record: the payout, the reason, the section, the
 * calculation, and who decided it and when. Anything to answer follows the reason. */
export function DecisionRecord({
  decision,
  children,
}: Readonly<{ decision: Decision; children?: ReactNode }>) {
  return (
    <>
      {decision.decision === "approve" && (
        <p className="payout">{money(decision.payout)}</p>
      )}
      <p>{decision.reason}</p>
      {children}
      <p className="muted">Relied on: {decision.section}</p>
      {decision.calculation.length > 0 && <Calculation decision={decision} />}
      <p className="muted">
        Decided by {decision.decided_by} on {dateTime(decision.decided_at)},
        under claims manual version {decision.manual_version}
      </p>
    </>
  );
}

function Undecided({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <section className="panel">
      <h2>Decision</h2>
      <p className="muted">
        {claim.sent_back.length > 0
          ? "The last decision was sent back, and the agent has not decided the claim again yet."
          : "The agent has not decided this claim yet."}
      </p>
    </section>
  );
}

function Payment({ claim }: Readonly<{ claim: Claim }>) {
  const { decision, payment } = claim;
  if (payment)
    return (
      <p className="muted">
        Paid {money(payment.amount)} by {payment.paid_by} on{" "}
        {dateTime(payment.paid_at)}
      </p>
    );
  return decision?.decision === "approve" ? (
    <p className="muted">Not paid yet</p>
  ) : null;
}

/** The agent's decision, with a handler's answer to it when it needs one. */
export function DecisionPanel({
  claim,
  onAnswered,
}: Readonly<{ claim: Claim; onAnswered: (claim: Claim) => Promise<void> }>) {
  const { decision } = claim;
  if (!decision) return <Undecided claim={claim} />;
  const held =
    claim.status === "awaiting_signoff" && claim.evaluation_id === null;
  return (
    <section className="panel" aria-label="Decision">
      <div className="panel-head">
        <h2>Decision</h2>
        <DecisionBadge decision={decision.decision} />
      </div>
      <DecisionRecord decision={decision}>
        {held && <SignOff claim={claim} onAnswered={onAnswered} />}
      </DecisionRecord>
      {decision.signed_off_at && (
        <p className="muted">
          Signed off by {signedOffBy(claim)} on{" "}
          {dateTime(decision.signed_off_at)}
        </p>
      )}
      <Payment claim={claim} />
    </section>
  );
}
