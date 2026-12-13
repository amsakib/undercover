import type { Decision, Round, RunStatus, Status, VersionStatus } from "./api";
import { RUN_STATUS_LABELS, STATUS_LABELS } from "./format";
import { Icon, type IconName } from "./icons";

/** Blue is the agent working, amber a person needed, green and red how something
 * ended, and grey nothing to look at. */
export type Tone = "blue" | "amber" | "green" | "red" | "grey";

/** A dot and a word. The dot pulses while the agent works. */
function StatusWord({
  tone,
  children,
}: Readonly<{ tone: Tone; children: string }>) {
  const live = tone === "blue" ? " live" : "";
  return <span className={`status tone-${tone}${live}`}>{children}</span>;
}

/** A tinted tag, only for a decision or a verdict. */
function Tag({
  tone,
  icon,
  children,
}: Readonly<{ tone: Tone; icon?: IconName; children: string }>) {
  return (
    <span className={`tag tone-${tone}`}>
      {icon && <Icon name={icon} size={14} />}
      {children}
    </span>
  );
}

export function VersionBadge({ status }: Readonly<{ status: VersionStatus }>) {
  switch (status) {
    case "current":
      return <Tag tone="green">Current</Tag>;
    case "kept":
      return <Tag tone="green">Kept</Tag>;
    case "rolled_back":
      return <Tag tone="red">Rolled back</Tag>;
    case "tried":
      return <StatusWord tone="blue">Being tried</StatusWord>;
  }
}

export function RoundBadge({
  round,
}: Readonly<{ round: Pick<Round, "stage" | "verdict"> }>) {
  if (round.stage === "stopped")
    return <StatusWord tone="grey">Stopped</StatusWord>;
  if (round.stage === "awaiting_change" || round.stage === "awaiting_recipe")
    return <StatusWord tone="amber">Waiting for approval</StatusWord>;
  if (round.stage !== "finished")
    return <StatusWord tone="blue">Working</StatusWord>;
  if (round.verdict === "kept") return <Tag tone="green">Kept</Tag>;
  if (round.verdict === "rolled_back") return <Tag tone="red">Rolled back</Tag>;
  return <StatusWord tone="grey">Nothing tried</StatusWord>;
}

const CLAIM_TONES: Record<Status, Tone> = {
  waiting: "grey",
  in_progress: "blue",
  awaiting_signoff: "amber",
  sent_back: "grey",
  stopped: "grey",
  decided: "grey",
  needs_handler: "amber",
};

export function ClaimBadge({ status }: Readonly<{ status: Status }>) {
  return (
    <StatusWord tone={CLAIM_TONES[status]}>{STATUS_LABELS[status]}</StatusWord>
  );
}

const DECISIONS: Record<Decision["decision"], [Tone, string]> = {
  approve: ["green", "Approved"],
  decline: ["red", "Declined"],
  refer: ["amber", "Referred"],
};

export function DecisionBadge({
  decision,
}: Readonly<{ decision: Decision["decision"] }>) {
  const [tone, word] = DECISIONS[decision];
  return (
    <Tag tone={tone} icon={decision}>
      {word}
    </Tag>
  );
}

const RUN_TONES: Record<RunStatus, Tone> = {
  running: "blue",
  finished: "grey",
  stopped: "grey",
};

export function RunBadge({ status }: Readonly<{ status: RunStatus }>) {
  return (
    <StatusWord tone={RUN_TONES[status]}>
      {RUN_STATUS_LABELS[status]}
    </StatusWord>
  );
}
