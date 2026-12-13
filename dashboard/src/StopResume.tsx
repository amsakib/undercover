import { useState } from "react";
import { api, type Run, type RunClaim } from "./api";
import { Icon, type IconName } from "./icons";

/** A button that asks the backend for something, with its reason beside it when it
 * refuses. */
function AskButton({
  label,
  icon,
  ask,
  onAsked,
}: Readonly<{
  label: string;
  icon: IconName;
  ask: () => Promise<unknown>;
  onAsked: () => void;
}>) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  return (
    <span className="actions">
      <button
        type="button"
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
        <Icon name={icon} />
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
    <button type="button" disabled>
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
        icon="stop"
        ask={() => api.stopClaim(claim.claim_id)}
        onAsked={onAsked}
      />
    );
  if (claim.status === "stopped")
    return (
      <AskButton
        key="resume"
        label="Resume"
        icon="resume"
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
        icon="stop"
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
      icon="resume"
      ask={() => api.resumeDispatch(run.run_id)}
      onAsked={onAsked}
    />
  );
}
