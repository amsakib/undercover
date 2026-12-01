import type { Run, RunSummary } from "./api";
import { DecisionChip, StatusChip } from "./Chip";
import { cost, duration, money, RUN_STATUS_LABELS, time } from "./format";

function claimList(ids: string[]) {
  return ids.map((id, i) => (
    <span key={id}>
      {i > 0 && ", "}
      <a href={`#/claims/${id}`}>{id}</a>
    </span>
  ));
}

function Summary({ summary }: Readonly<{ summary: RunSummary }>) {
  return (
    <ul className="summary" aria-label="Summary">
      <li>
        {summary.approved} approved, {summary.declined} declined,{" "}
        {summary.referred} referred
      </li>
      {summary.awaiting_signoff.map((held) => (
        <li key={held.claim_id}>
          <a href={`#/claims/${held.claim_id}`}>{held.claim_id}</a>:{" "}
          {money(held.payout)} waiting for a handler&apos;s sign-off
        </li>
      ))}
      {summary.needs_handler.length > 0 && (
        <li>Left for a handler: {claimList(summary.needs_handler)}</li>
      )}
      {summary.in_progress.length > 0 && (
        <li>Still in progress: {claimList(summary.in_progress)}</li>
      )}
    </ul>
  );
}

export function RunPanel({ run }: Readonly<{ run: Run }>) {
  const running = run.status === "running";
  return (
    <section className="panel" aria-label="Dispatch">
      <div className="panel-head">
        <h2>{running ? "Current dispatch" : "Last dispatch"}</h2>
        <p className="muted">
          {run.concurrency} claim agents at once ·{" "}
          {RUN_STATUS_LABELS[run.status]} · {run.model}
        </p>
      </div>
      <div className="run-totals">
        <span>
          <span className="muted">Claims</span>
          <strong>{run.claims.length}</strong>
        </span>
        <span>
          <span className="muted">Model cost</span>
          <strong className="mono">{cost(run.cost)}</strong>
        </span>
        <span>
          <span className="muted">Time</span>
          <strong className="mono">{duration(run.seconds)}</strong>
        </span>
      </div>
      {run.claims.length === 0 ? (
        <p className="muted">No claims were waiting or in progress.</p>
      ) : (
        <div className="table-wrap">
          <table aria-label="Dispatch claims">
            <thead>
              <tr>
                <th>Claim</th>
                <th>Status</th>
                <th>Decision</th>
                <th>Started</th>
                <th className="num">Time</th>
                <th className="num">Model cost</th>
              </tr>
            </thead>
            <tbody>
              {run.claims.map((claim) => (
                <tr key={claim.claim_id}>
                  <td>
                    <a className="mono" href={`#/claims/${claim.claim_id}`}>
                      {claim.claim_id}
                    </a>
                  </td>
                  <td>
                    <StatusChip status={claim.status} />
                  </td>
                  <td>
                    {claim.decision ? (
                      <span className="decision-cell">
                        <DecisionChip decision={claim.decision.decision} />
                        <span className="mono">
                          {money(claim.decision.payout)}
                        </span>
                      </span>
                    ) : (
                      <span className="muted">None yet</span>
                    )}
                  </td>
                  <td className="mono">
                    {claim.started_at ? time(claim.started_at) : "Not yet"}
                  </td>
                  <td className="num mono">{duration(claim.seconds)}</td>
                  <td className="num mono">{cost(claim.cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!running && <Summary summary={run.summary} />}
    </section>
  );
}
