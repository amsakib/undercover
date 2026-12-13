import type { Concurrency } from "./useStart";

export function ConcurrencyInput({
  concurrency,
}: Readonly<{ concurrency: Concurrency }>) {
  const { settings, value, setValue } = concurrency;
  return (
    <label className="field">
      <span>Claim agents at once</span>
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
        <span className="muted small">1 to {settings.max_concurrency}</span>
      )}
    </label>
  );
}
