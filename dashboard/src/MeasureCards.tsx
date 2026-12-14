import type { Measures } from "./api";
import { change, MAIN_MEASURES, measure, type Change } from "./measures";
import { Line, PanelSkeleton, Rows, Skeleton } from "./Skeleton";

function ChangeNote({ change }: Readonly<{ change: Change }>) {
  if (change.better === null)
    return <span className="measure-change">{change.text}</span>;
  const tone = change.better ? "green" : "red";
  return (
    <span className={`measure-change tone-${tone}`}>
      {change.text}
      <span className="sr-only">{change.better ? ", better" : ", worse"}</span>
    </span>
  );
}

/** The five main measures, each with its change from an earlier evaluation's. */
export function MeasureCards({
  measures,
  before,
}: Readonly<{ measures: Measures; before?: Measures }>) {
  return (
    <ul className="measures" aria-label="Measures">
      {MAIN_MEASURES.map(({ key, label }) => {
        const moved = before && change(key, measures, before);
        return (
          <li key={key}>
            <span className="measure-label">{label}</span>
            <span className="measure-value">{measure(measures, key)}</span>
            {moved && <ChangeNote change={moved} />}
          </li>
        );
      })}
    </ul>
  );
}

/** The five measures and the table under them, as both pages of evaluations load. */
export function MeasuresSkeleton({
  label,
  table,
}: Readonly<{ label: string; table?: string }>) {
  return (
    <Skeleton label={label}>
      <div className="panel">
        <ul className="measures">
          {MAIN_MEASURES.map(({ key, label }) => (
            <li key={key}>
              <span className="measure-label">{label}</span>
              <span className="measure-value">
                <Line width="60%" />
              </span>
            </li>
          ))}
        </ul>
      </div>
      <PanelSkeleton title={table}>
        <Rows />
      </PanelSkeleton>
    </Skeleton>
  );
}
