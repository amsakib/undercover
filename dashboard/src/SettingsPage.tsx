import { useEffect, useState, type SyntheticEvent } from "react";
import {
  api,
  type MeasureName,
  type PlatformSettings,
  type SettingsRecord,
} from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { dateTime, money } from "./format";
import { useHandler } from "./handler";
import { PageState } from "./PageState";
import { ModelName } from "./ModelFigures";
import { PageHeader } from "./PageHeader";
import { Lines, PanelSkeleton, Skeleton } from "./Skeleton";
import { useAction } from "./useAction";
import "./settings.css";

const MEASURES: [MeasureName, string][] = [
  ["accuracy", "Accuracy"],
  ["grade", "Grade"],
  ["cost_per_claim", "Cost per claim"],
  ["seconds_per_claim", "Time per claim"],
];

function NumberField({
  label,
  value,
  step,
  unit,
  disabled,
  onChange,
}: Readonly<{
  label: string;
  value: number;
  step: number;
  unit: string;
  disabled: boolean;
  onChange: (value: number) => void;
}>) {
  return (
    <label className="field">
      <span>{label}</span>
      <span className="field-input">
        <input
          type="number"
          aria-label={label}
          step={step}
          min={0}
          value={value}
          disabled={disabled}
          onChange={(e) => {
            onChange(Number(e.target.value));
          }}
        />
        <span className="muted">{unit}</span>
      </span>
    </label>
  );
}

function SettingsForm({
  record,
  saved,
  onSaved,
}: Readonly<{
  record: SettingsRecord;
  saved: boolean;
  onSaved: (record: SettingsRecord) => void;
}>) {
  const handler = useHandler();
  const refused = handler?.approval_refused ?? null;
  const readOnly = !handler || refused !== null;
  const [draft, setDraft] = useState<PlatformSettings>(record.settings);
  const [confirming, setConfirming] = useState(false);
  const { busy, failed, send, forget } = useAction();

  const set = (change: Partial<PlatformSettings>) => {
    setDraft({ ...draft, ...change });
  };
  const setMargin = (
    kind: "noise" | "tolerance",
    name: MeasureName,
    value: number,
  ) => {
    set({ [kind]: { ...draft[kind], [name]: value } });
  };

  const save = () => {
    send("save", () => api.changeSettings(draft).then(onSaved));
  };

  return (
    <form
      className="panel settings-form"
      onSubmit={(event: SyntheticEvent) => {
        event.preventDefault();
        setConfirming(true);
      }}
    >
      <h2>Platform settings</h2>
      {refused && <p className="notice">{refused}</p>}
      <fieldset disabled={readOnly}>
        <legend>Payouts</legend>
        <NumberField
          label="Approval limit"
          value={draft.approval_limit}
          step={50}
          unit="US dollars"
          disabled={readOnly}
          onChange={(approval_limit) => {
            set({ approval_limit });
          }}
        />
      </fieldset>
      <fieldset disabled={readOnly}>
        <legend>Business objectives, on the held-out set</legend>
        <NumberField
          label="Lowest accuracy"
          value={draft.objectives.accuracy}
          step={0.05}
          unit="share of claims, 0 to 1"
          disabled={readOnly}
          onChange={(accuracy) => {
            set({ objectives: { ...draft.objectives, accuracy } });
          }}
        />
        <NumberField
          label="Lowest grade"
          value={draft.objectives.grade}
          step={0.1}
          unit="0 (F) to 3 (A)"
          disabled={readOnly}
          onChange={(value) => {
            set({ objectives: { ...draft.objectives, grade: value } });
          }}
        />
      </fieldset>
      {(["noise", "tolerance"] as const).map((kind) => (
        <fieldset key={kind} disabled={readOnly}>
          <legend>
            {kind === "noise"
              ? "Noise: how far a measure must improve to count"
              : "Tolerance: how far a measure may get worse"}
          </legend>
          {MEASURES.map(([name, word]) => (
            <NumberField
              key={name}
              label={word}
              value={draft[kind][name]}
              step={0.05}
              unit={
                name === "accuracy" || name === "grade"
                  ? "difference"
                  : "fraction of the old value"
              }
              disabled={readOnly}
              onChange={(value) => {
                setMargin(kind, name, value);
              }}
            />
          ))}
        </fieldset>
      ))}
      <fieldset disabled={readOnly}>
        <legend>Rounds of improvement</legend>
        <NumberField
          label="Spending limit for each round"
          value={draft.spending_limit}
          step={0.05}
          unit="US dollars"
          disabled={readOnly}
          onChange={(spending_limit) => {
            set({ spending_limit });
          }}
        />
        <NumberField
          label="Claim agents at once"
          value={draft.agents_at_once}
          step={1}
          unit="in a round's evaluations, 1 to 25"
          disabled={readOnly}
          onChange={(agents_at_once) => {
            set({ agents_at_once });
          }}
        />
      </fieldset>
      {!readOnly && (
        <div className="actions">
          <button type="submit" className="primary">
            Save settings
          </button>
          {saved && draft === record.settings && (
            <span className="muted" role="status">
              Saved
            </span>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirming}
        title="Save the settings?"
        confirm="Save settings"
        working="Saving"
        busy={busy !== null}
        problem={
          failed
            ? `The settings weren't saved: ${failed.reason}. Nothing changed.`
            : undefined
        }
        onConfirm={save}
        onCancel={() => {
          forget();
          setConfirming(false);
        }}
      >
        <p>
          The new settings apply to rounds started from now on and to decisions
          recorded after this. The change is recorded with your name.
        </p>
      </ConfirmDialog>
    </form>
  );
}

function ModelsAllowed({ record }: Readonly<{ record: SettingsRecord }>) {
  return (
    <section className="panel">
      <h2>Models the claim agent may use</h2>
      <p className="muted">
        Set in data/models.json. They can&apos;t be changed here.
      </p>
      <div className="table-wrap">
        <table aria-label="Models allowed">
          <thead>
            <tr>
              <th>Model</th>
              <th>Reasoning efforts</th>
              <th className="num">Input, per million tokens</th>
              <th className="num">Output, per million tokens</th>
            </tr>
          </thead>
          <tbody>
            {record.models_allowed.map((m) => (
              <tr key={m.model}>
                <td>
                  <ModelName id={m.model} />
                </td>
                <td>{m.reasoning_efforts.join(", ")}</td>
                <td className="num">{money(m.input_price)}</td>
                <td className="num">{money(m.output_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Changes({ record }: Readonly<{ record: SettingsRecord }>) {
  return (
    <section className="panel">
      <h2>Changes</h2>
      {record.changes.length === 0 ? (
        <p className="muted">
          No changes yet. The settings are the ones UnderCover started with.
        </p>
      ) : (
        <ul className="changes" aria-label="Changes">
          {record.changes.map((c) => (
            <li key={c.changed_at + c.changed_by}>
              <strong>{c.changed_by_name ?? c.changed_by}</strong>{" "}
              <span className="muted">{dateTime(c.changed_at)}</span>
              <span>: {changedNames(c.before, c.after)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function changedNames(before: PlatformSettings, after: PlatformSettings) {
  const names: Record<keyof PlatformSettings, string> = {
    approval_limit: "approval limit",
    objectives: "business objectives",
    noise: "noise",
    tolerance: "tolerance",
    spending_limit: "spending limit",
    agents_at_once: "claim agents at once",
  };
  const changed = (Object.keys(names) as (keyof PlatformSettings)[]).filter(
    (key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]),
  );
  return changed.length
    ? `changed the ${changed.map((key) => names[key]).join(", ")}`
    : "saved with no change";
}

export function SettingsPage() {
  const [record, setRecord] = useState<SettingsRecord | null>(null);
  const [saves, setSaves] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api
      .settings()
      .then(setRecord)
      .catch(() => {
        setFailed(true);
      });
  }, []);

  return (
    <>
      <PageHeader
        title="Settings"
        purpose="The platform's settings, which every part of UnderCover reads, and the models the claim agent may use."
      />
      {failed && (
        <PageState>
          The settings didn&apos;t load. Check that the backend is running, then
          refresh the page.
        </PageState>
      )}
      {!failed && !record && (
        <Skeleton label="Loading the settings">
          <PanelSkeleton title="Platform settings">
            <Lines />
            <Lines />
            <Lines />
          </PanelSkeleton>
        </Skeleton>
      )}
      {record && (
        <>
          <SettingsForm
            key={saves}
            record={record}
            saved={saves > 0}
            onSaved={(changed) => {
              setRecord(changed);
              setSaves(saves + 1);
            }}
          />
          <ModelsAllowed record={record} />
          <Changes record={record} />
        </>
      )}
    </>
  );
}
