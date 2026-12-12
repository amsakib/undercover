import type { Run } from "./api";

/** Why a run stopped, when it did. */
export function StopReason({
  run,
}: Readonly<{ run: Pick<Run, "stop_reason"> }>) {
  if (!run.stop_reason) return null;
  return <p>Why it stopped: {run.stop_reason}</p>;
}
