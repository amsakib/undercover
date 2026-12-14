import type { Run, RunSummary, Status } from "./api";
import { dateTime, duration, money } from "./format";
import { ModelCost, ModelName } from "./ModelFigures";
import { RunningTime } from "./RunningTime";
import { RunBadge } from "./StatusBadge";
import { DispatchStopResume } from "./StopResume";
import { StopReason } from "./StopReason";

const LEFT: Status[] = ["in_progress", "waiting", "sent_back", "stopped"];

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

function claimsDone(run: Run): number {
  return run.claims.filter((claim) => !LEFT.includes(claim.status)).length;
}

/** How far a dispatch has got while it runs, and what it came to once it ends. */
function Outcome({ run }: Readonly<{ run: Run }>) {
  const { claims, summary } = run;
  if (claims.length === 0)
    return <span>No claims were waiting or in progress</span>;
  if (run.status !== "running")
    return (
      <span>
        {summary.approved} approved, {summary.declined} declined,{" "}
        {summary.referred} referred
      </span>
    );
  return (
    <span>
      {claimsDone(run)} of {claims.length} done, {summary.in_progress.length}{" "}
      working
    </span>
  );
}

function Progress({ run }: Readonly<{ run: Run }>) {
  return (
    <progress
      aria-label="Claims done"
      max={Math.max(run.claims.length, 1)}
      value={claimsDone(run)}
    />
  );
}

/** The latest dispatch on one line, with the rest of it a click away. */
export function DispatchStrip({
  run,
  onlyRun,
  onOnlyRun,
  onAsked,
}: Readonly<{
  run: Run;
  onlyRun: boolean;
  onOnlyRun: (only: boolean) => void;
  onAsked: () => Promise<void>;
}>) {
  const running = run.status === "running";
  return (
    <section className="panel dispatch" aria-label="Dispatch">
      <div className="dispatch-line">
        <h2>{running ? "Current dispatch" : "Latest dispatch"}</h2>
        <RunBadge status={run.status} />
        <Outcome run={run} />
        <span className="figure muted">
          {running ? (
            <RunningTime since={run.started_at} />
          ) : (
            duration(run.seconds)
          )}{" "}
          · <ModelCost amount={run.cost} />
        </span>
        <div className="actions">
          <button
            type="button"
            className="quiet"
            aria-pressed={onlyRun}
            onClick={() => {
              onOnlyRun(!onlyRun);
            }}
          >
            {onlyRun ? "Show every claim" : "Show only its claims"}
          </button>
          <DispatchStopResume run={run} onAsked={onAsked} />
        </div>
      </div>
      {running && <Progress run={run} />}
      {run.stopping && (
        <p>
          {run.stop_reason}. Each claim stops before its next model call, which
          can take a couple of minutes.
        </p>
      )}
      {!running && <StopReason run={run} />}
      <details>
        <summary>Details</summary>
        <p className="muted">
          Dispatch {run.run_id}, started {dateTime(run.started_at)}, with{" "}
          {run.concurrency} claim agents at once on <ModelName id={run.model} />{" "}
          at {run.reasoning_effort} effort
        </p>
        {!running && <Summary summary={run.summary} />}
      </details>
    </section>
  );
}
