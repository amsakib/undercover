import { api, type Run, type RunSummary } from "./api";
import { ConcurrencyInput, StartMessage } from "./ConcurrencyInput";
import { StopReason } from "./StopReason";
import { useStart } from "./useStart";
import { ClaimBadge, DecisionBadge, RunBadge } from "./StatusBadge";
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
      {summary.sent_back.length > 0 && (
        <li>Sent back to the agent: {claimList(summary.sent_back)}</li>
      )}
      {summary.needs_handler.length > 0 && (
        <li>Left for a handler: {claimList(summary.needs_handler)}</li>
      )}
      {summary.in_progress.length > 0 && (
        <li>Still in progress: {claimList(summary.in_progress)}</li>
      )}
    </ul>
  );
}

function StartDispatch() {
  const start = useStart(api.startDispatch);
  return (
    <form
      className="start-form"
      aria-label="Start a dispatch"
      onSubmit={(event) => {
        event.preventDefault();
        start.submit((n) => n);
      }}
    >
      <ConcurrencyInput concurrency={start.concurrency} />
      <button type="submit" disabled={start.concurrency.value === null}>
        Start dispatch
      </button>
      <StartMessage start={start} started="Dispatch started." />
    </form>
  );
}

function RunDetails({ run }: Readonly<{ run: Run }>) {
  const running = run.status === "running";
  return (
    <>
      <div className="panel-head">
        <div className="heading-with-badge">
          <h3>{running ? "Current dispatch" : "Last dispatch"}</h3>
          <RunBadge status={run.status} />
        </div>
        <p className="muted">
          {run.concurrency} claim agents at once ·{" "}
          {RUN_STATUS_LABELS[run.status]} · {run.model}
        </p>
      </div>
      <StopReason run={run} />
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
                    <ClaimBadge status={claim.status} />
                  </td>
                  <td>
                    {claim.decision ? (
                      <span className="decision-cell">
                        <DecisionBadge decision={claim.decision.decision} />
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
    </>
  );
}

export function RunPanel({ run }: Readonly<{ run: Run | null }>) {
  return (
    <section className="panel" aria-label="Dispatch">
      <h2>Dispatch</h2>
      <StartDispatch />
      {run ? (
        <RunDetails run={run} />
      ) : (
        <p className="muted">No dispatch has run yet.</p>
      )}
    </section>
  );
}
