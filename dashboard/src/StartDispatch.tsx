import { useState } from "react";
import { api } from "./api";
import { StartDialog } from "./StartDialog";
import { useStart } from "./useStart";

export function StartDispatch({
  onStarted,
}: Readonly<{ onStarted: () => Promise<void> }>) {
  const start = useStart(api.startDispatch, onStarted);
  const [chosen, setChosen] = useState<string | null>(null);
  const { settings } = start.concurrency;
  const maxClaims = chosen ?? settings?.default_max_claims.toString() ?? "";
  return (
    <StartDialog
      start={start}
      button="Start dispatch"
      title="Start a dispatch"
      confirm="Start dispatch"
      body={(concurrency) => ({
        concurrency,
        max_claims: maxClaims === "" ? null : Number(maxClaims),
      })}
    >
      <label className="field">
        <span>Claims to work</span>
        <input
          type="number"
          min={1}
          value={maxClaims}
          disabled={settings === null}
          onChange={(event) => {
            setChosen(event.target.value);
          }}
        />
        <span className="muted small">
          {maxClaims === ""
            ? "Every claim will be worked"
            : "At most, oldest first. Leave it empty for every claim."}
        </span>
      </label>
    </StartDialog>
  );
}
