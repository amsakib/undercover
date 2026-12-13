import { useEffect, useState } from "react";
import { duration } from "./format";

/** The time since something started, after any time before it, counting up. */
export function RunningTime({
  since,
  before = 0,
}: Readonly<{ since: string; before?: number }>) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);
    return () => {
      clearInterval(timer);
    };
  }, []);
  return (
    <>{duration(before + Math.max(0, (now - Date.parse(since)) / 1000))}</>
  );
}

/** The agent's time on a claim, counting up while it works. */
export function WorkTime({
  work,
}: Readonly<{ work: { working_since: string | null; seconds: number } }>) {
  return work.working_since ? (
    <RunningTime since={work.working_since} before={work.seconds} />
  ) : (
    <>{duration(work.seconds)}</>
  );
}
