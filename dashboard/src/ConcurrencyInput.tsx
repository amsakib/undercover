import type { Concurrency, Start } from "./useStart";

export function ConcurrencyInput({
  concurrency,
}: Readonly<{ concurrency: Concurrency }>) {
  const { settings, value, setValue } = concurrency;
  return (
    <label>
      Claim agents at once{" "}
      <input
        type="number"
        min={1}
        max={settings?.max_concurrency}
        value={value ?? ""}
        disabled={settings === null}
        onChange={(event) => {
          setValue(Number(event.target.value));
        }}
      />
      {settings && (
        <span className="muted"> (1 to {settings.max_concurrency})</span>
      )}
    </label>
  );
}

export function StartMessage<T>({
  start,
  started,
}: Readonly<{ start: Start<T>; started: string }>) {
  if (!start.message) return null;
  return (
    <p className={start.failed ? "error" : "muted"} role="status">
      {start.failed ? start.message : started}
    </p>
  );
}
