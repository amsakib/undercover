import type { Run, RunSummary } from "./api";
import { ModelCost, ModelName } from "./ModelFigures";
import "./claims.css";
import { StartDispatch } from "./StartDispatch";
import { ClaimStopResume, DispatchStopResume } from "./StopResume";
import { StopReason } from "./StopReason";
import { ClaimBadge, DecisionBadge, RunBadge } from "./StatusBadge";
import { duration, money, RUN_STATUS_LABELS, time } from "./format";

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
      {summary.stopped.length > 0 && (
        <li>Stopped: {claimList(summary.stopped)}</li>
      )}
      {summary.in_progress.length > 0 && (
        <li>Still in progress: {claimList(summary.in_progress)}</li>
      )}
      {summary.not_started.length > 0 && (
        <li>Not started: {claimList(summary.not_started)}</li>
      )}
    </ul>
  );
}

function RunDetails({
  run,
  onAsked,
}: Readonly<{ run: Run; onAsked: () => void }>) {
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
          {RUN_STATUS_LABELS[run.status]} · <ModelName id={run.model} />
        </p>
      </div>
      {run.stopping && (
        <p>
          {run.stop_reason}. Each claim stops before its next model call, which
          can take a couple of minutes.
        </p>
      )}
      {!running && <StopReason run={run} />}
      <div className="run-actions">
        <DispatchStopResume run={run} onAsked={onAsked} />
      </div>
      <div className="run-totals">
        <span>
          <span className="muted">Claims</span>
          <strong>{run.claims.length}</strong>
        </span>
        <span>
          <span className="muted">Model cost</span>
          <strong className="figure">
            <ModelCost amount={run.cost} />
          </strong>
        </span>
        <span>
          <span className="muted">Time</span>
          <strong className="figure">{duration(run.seconds)}</strong>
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
                <th>Stop or resume</th>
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
                        <span className="figure">
                          {money(claim.decision.payout)}
                        </span>
                      </span>
                    ) : (
                      <span className="muted">None yet</span>
                    )}
                  </td>
                  <td className="figure">
                    {claim.started_at ? time(claim.started_at) : "Not yet"}
                  </td>
                  <td className="num">{duration(claim.seconds)}</td>
                  <td className="num">
                    <ModelCost amount={claim.cost} />
                  </td>
                  <td>
                    <ClaimStopResume claim={claim} onAsked={onAsked} />
                  </td>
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

export function RunPanel({
  run,
  onAsked,
}: Readonly<{ run: Run | null; onAsked: () => void }>) {
  return (
    <section className="panel" aria-label="Dispatch">
      <h2>Dispatch</h2>
      <StartDispatch />
      {run ? (
        <RunDetails run={run} onAsked={onAsked} />
      ) : (
        <p className="muted">No dispatch has run yet.</p>
      )}
    </section>
  );
}
