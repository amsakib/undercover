import { useState } from "react";
import { api } from "./api";
import { ConcurrencyInput, StartMessage } from "./ConcurrencyInput";
import { Icon } from "./icons";
import { useStart } from "./useStart";

/** How many claims a dispatch may work, where an empty box means every claim. */
function MaxClaimsInput({
  value,
  disabled,
  onChange,
}: Readonly<{
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}>) {
  return (
    <label>
      Claims to work{" "}
      <input
        type="number"
        min={1}
        value={value}
        disabled={disabled}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      />
      {!disabled && (
        <span className="muted">
          {" "}
          {value === ""
            ? "(every claim will be worked)"
            : "(at most, oldest first; empty for all)"}
        </span>
      )}
    </label>
  );
}

export function StartDispatch() {
  const start = useStart(api.startDispatch);
  const [chosen, setChosen] = useState<string | null>(null);
  const { settings } = start.concurrency;
  const maxClaims = chosen ?? settings?.default_max_claims.toString() ?? "";
  return (
    <form
      className="start-form"
      aria-label="Start a dispatch"
      onSubmit={(event) => {
        event.preventDefault();
        start.submit((concurrency) => ({
          concurrency,
          max_claims: maxClaims === "" ? null : Number(maxClaims),
        }));
      }}
    >
      <ConcurrencyInput concurrency={start.concurrency} />
      <MaxClaimsInput
        value={maxClaims}
        disabled={settings === null}
        onChange={setChosen}
      />
      <button
        type="submit"
        className="primary"
        disabled={start.concurrency.value === null}
      >
        <Icon name="start" />
        Start dispatch
      </button>
      <StartMessage start={start} started="Dispatch started." />
    </form>
  );
}
