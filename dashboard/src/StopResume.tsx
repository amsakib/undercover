import { api, type Run, type RunClaim } from "./api";
import { BusyButton } from "./BusyButton";
import { useAction } from "./useAction";

type Ask = "stop" | "resume";

const WORKING = { stop: "Stopping", resume: "Resuming" };

/** The one thing a handler can ask for now, if any, with its reason beside it when
 * the backend refuses. It stays while the request is on its way, even when the page
 * has already read the new status. */
function StopResume({
  stopping,
  offer,
  onAsked,
}: Readonly<{
  stopping: boolean;
  offer: { ask: Ask; label: string; send: () => Promise<unknown> } | null;
  onAsked: () => Promise<void>;
}>) {
  const { busy, failed, send } = useAction<Ask>();
  const doing = busy ?? (stopping ? "stop" : null);
  if (!doing && !offer) return null;
  return (
    <span className="actions">
      <BusyButton
        icon={offer?.ask}
        busy={doing !== null}
        working={WORKING[doing ?? "stop"]}
        onClick={() => {
          if (offer) send(offer.ask, () => offer.send().then(onAsked));
        }}
      >
        {offer?.label}
      </BusyButton>
      {failed && failed.what === offer?.ask && (
        <span className="error" role="status">
          {failed.reason}
        </span>
      )}
    </span>
  );
}

/** Stop the agent's work on a claim in progress, or resume a claim that was
 * stopped. */
export function ClaimStopResume({
  claim,
  onAsked,
}: Readonly<{
  claim: Pick<RunClaim, "claim_id" | "status" | "stopping">;
  onAsked: () => Promise<void>;
}>) {
  const offer = () => {
    if (claim.status === "in_progress")
      return {
        ask: "stop",
        label: "Stop",
        send: () => api.stopClaim(claim.claim_id),
      } as const;
    if (claim.status === "stopped")
      return {
        ask: "resume",
        label: "Resume",
        send: () => api.resumeClaim(claim.claim_id),
      } as const;
    return null;
  };
  return (
    <StopResume stopping={claim.stopping} offer={offer()} onAsked={onAsked} />
  );
}

/** Stop the running dispatch, or resume one that ended with claims left to work. */
export function DispatchStopResume({
  run,
  onAsked,
}: Readonly<{ run: Run; onAsked: () => Promise<void> }>) {
  const left = run.unfinished.length;
  const offer = () => {
    if (run.status === "running")
      return {
        ask: "stop",
        label: "Stop dispatch",
        send: () => api.stopDispatch(run.run_id),
      } as const;
    if (left > 0)
      return {
        ask: "resume",
        label: `Resume dispatch (${String(left)} ${left === 1 ? "claim" : "claims"} left)`,
        send: () => api.resumeDispatch(run.run_id),
      } as const;
    return null;
  };
  return (
    <StopResume stopping={run.stopping} offer={offer()} onAsked={onAsked} />
  );
}
