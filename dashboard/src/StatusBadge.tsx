import type { VersionStatus } from "./api";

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
