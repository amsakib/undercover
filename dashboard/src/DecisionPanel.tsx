import type { Claim, Decision } from "./api";
import { dateTime, money } from "./format";
import { DecisionBadge } from "./StatusBadge";

function Calculation({ decision }: Readonly<{ decision: Decision }>) {
  return (
    <table aria-label="Calculation">
      <tbody>
        {decision.calculation.map((line, i) => (
          <tr key={`${String(i)} ${line.step}`}>
            <td>{line.step}</td>
            <td className="num mono">{money(line.amount)}</td>
          </tr>
        ))}
        <tr className="total">
          <td>Payout</td>
          <td className="num mono">{money(decision.payout)}</td>
        </tr>
      </tbody>
    </table>
  );
}

/** A decision's complete record: the payout, the reason, the section, the
 * calculation, and who decided it and when. */
export function DecisionRecord({ decision }: Readonly<{ decision: Decision }>) {
  return (
    <>
      <p className="payout mono">{money(decision.payout)}</p>
      <p>{decision.reason}</p>
      <p className="muted">Relied on: {decision.section}</p>
      {decision.calculation.length > 0 && <Calculation decision={decision} />}
      <p className="muted">
        Decided by {decision.decided_by} on {dateTime(decision.decided_at)},
        under claims manual version {decision.manual_version}
      </p>
    </>
  );
}

export function DecisionPanel({ claim }: Readonly<{ claim: Claim }>) {
  const { decision, payment } = claim;
  if (!decision) {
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
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Decision</h2>
        <DecisionBadge decision={decision.decision} />
      </div>
      <DecisionRecord decision={decision} />
      {decision.signed_off_by && decision.signed_off_at && (
        <p className="muted">
          Signed off by {decision.signed_off_by} on{" "}
          {dateTime(decision.signed_off_at)}
        </p>
      )}
      {payment ? (
        <p className="muted">
          Paid {money(payment.amount)} by {payment.paid_by} on{" "}
          {dateTime(payment.paid_at)}
        </p>
      ) : (
        decision.decision === "approve" && <p className="muted">Not paid yet</p>
      )}
    </section>
  );
}
