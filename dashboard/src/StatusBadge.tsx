import type { Round, VersionStatus } from "./api";

export type Tone = "green" | "yellow" | "orange" | "blue" | "red" | "grey";

export function StatusBadge({
  tone,
  children,
}: Readonly<{ tone: Tone; children: string }>) {
  return <span className={`chip tone-${tone}`}>{children}</span>;
}

const VERSION_STATUSES: Record<VersionStatus, [Tone, string]> = {
  current: ["green", "Current"],
  kept: ["blue", "Kept"],
  rolled_back: ["red", "Rolled back"],
  tried: ["yellow", "Being tried"],
};

export function VersionBadge({ status }: Readonly<{ status: VersionStatus }>) {
  const [tone, word] = VERSION_STATUSES[status];
  return <StatusBadge tone={tone}>{word}</StatusBadge>;
}

function roundStatus(round: Round): [Tone, string] {
  if (round.stage === "stopped") return ["orange", "Stopped"];
  if (round.stage === "awaiting_change" || round.stage === "awaiting_recipe")
    return ["yellow", "Waiting for approval"];
  if (round.stage !== "finished") return ["blue", "Working"];
  if (round.verdict === "kept") return ["green", "Kept"];
  if (round.verdict === "rolled_back") return ["red", "Rolled back"];
  return ["grey", "Nothing tried"];
}

export function RoundBadge({ round }: Readonly<{ round: Round }>) {
  const [tone, word] = roundStatus(round);
  return <StatusBadge tone={tone}>{word}</StatusBadge>;
}
