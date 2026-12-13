import { useState } from "react";
import { api, type Run, type RunClaim } from "./api";

/** A button that asks the backend for something, with its reason beside it when it
 * refuses. */
function AskButton({
  label,
  secondary = false,
  ask,
  onAsked,
}: Readonly<{
  label: string;
  secondary?: boolean;
  ask: () => Promise<unknown>;
  onAsked: () => void;
}>) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  return (
    <span className="actions">
      <button
        type="button"
        className={secondary ? "secondary" : undefined}
        disabled={asking}
        onClick={() => {
          setAsking(true);
          setError("");
          ask()
            .then(onAsked)
            .catch((e: unknown) => {
              setError(e instanceof Error ? e.message : String(e));
            })
            .finally(() => {
              setAsking(false);
            });
        }}
      >
        {label}
      </button>
      {error && (
        <span className="error" role="status">
          {error}
        </span>
      )}
    </span>
  );
}

function Stopping() {
  return (
    <button type="button" className="secondary" disabled>
      Stopping
    </button>
  );
}

/** Stop the agent's work on a claim in progress, or resume a claim that was
 * stopped. */
export function ClaimStopResume({
  claim,
  onAsked,
}: Readonly<{
  claim: Pick<RunClaim, "claim_id" | "status" | "stopping">;
  onAsked: () => void;
}>) {
  if (claim.stopping) return <Stopping />;
  if (claim.status === "in_progress")
    return (
      <AskButton
        key="stop"
        label="Stop"
        secondary
        ask={() => api.stopClaim(claim.claim_id)}
        onAsked={onAsked}
      />
    );
  if (claim.status === "stopped")
    return (
      <AskButton
        key="resume"
        label="Resume"
        ask={() => api.resumeClaim(claim.claim_id)}
        onAsked={onAsked}
      />
    );
  return null;
}

/** Stop the running dispatch, or resume one that ended with claims left to work. */
export function DispatchStopResume({
  run,
  onAsked,
}: Readonly<{ run: Run; onAsked: () => void }>) {
  if (run.stopping) return <Stopping />;
  if (run.status === "running")
    return (
      <AskButton
        key="stop"
        label="Stop dispatch"
        secondary
        ask={() => api.stopDispatch(run.run_id)}
        onAsked={onAsked}
      />
    );
  const left = run.unfinished.length;
  if (left === 0) return null;
  return (
    <AskButton
      key="resume"
      label={`Resume dispatch (${String(left)} ${left === 1 ? "claim" : "claims"} left)`}
      ask={() => api.resumeDispatch(run.run_id)}
      onAsked={onAsked}
    />
  );
}
