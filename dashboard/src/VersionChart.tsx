import type { Measures, VersionRow, VersionStatus } from "./api";
import { percent } from "./format";
import { grade } from "./measures";

const HEIGHT = 160;
const TOP = 12;
const BOTTOM = 28;

const STATUS_WORDS: Record<VersionStatus, string> = {
  current: "Current",
  kept: "Kept",
  rolled_back: "Rolled back",
  tried: "Being tried",
};

interface Point {
  version: number;
  status: VersionStatus;
  measures: Measures;
}

interface Scale {
  label: string;
  /** The distance between two lines of the grid. */
  step: number;
  most: number;
  value: (measures: Measures) => number | null;
  tick: (value: number) => string;
  show: (value: number) => string;
}

const ACCURACY: Scale = {
  label: "Accuracy",
  step: 0.25,
  most: 1,
  value: (measures) => measures.accuracy,
  tick: percent,
  show: percent,
};

const GRADE: Scale = {
  label: "Explanation grade",
  step: 1,
  most: 3,
  value: (measures) => measures.grade,
  tick: String,
  show: grade,
};

function points(versions: VersionRow[]): Point[] {
  return versions
    .flatMap(({ version, status, scores }) =>
      scores.held_out.measures
        ? [{ version, status, measures: scores.held_out.measures }]
        : [],
    )
    .sort((a, b) => a.version - b.version);
}

const inLine = ({ status }: Point) => status === "kept" || status === "current";

/** One measure of each version. A line joins those that were kept. */
function MeasureChart({
  shown,
  scale,
}: Readonly<{ shown: Point[]; scale: Scale }>) {
  const placed = shown.flatMap((point, i) => {
    const value = scale.value(point.measures);
    const x = `${String(((i + 0.5) * 100) / shown.length)}%`;
    return value === null ? [] : [{ ...point, value, x }];
  });
  const least = Math.min(scale.most, ...placed.map((p) => p.value));
  const bottom = Math.max(
    0,
    Math.min(
      Math.floor(least / scale.step) * scale.step,
      scale.most - 2 * scale.step,
    ),
  );
  const y = (value: number) =>
    TOP +
    ((scale.most - value) / (scale.most - bottom)) * (HEIGHT - TOP - BOTTOM);
  const ticks = Array.from(
    { length: Math.round((scale.most - bottom) / scale.step) + 1 },
    (_, i) => bottom + i * scale.step,
  );
  const line = placed.filter(inLine);
  return (
    <div>
      <h3>{scale.label}</h3>
      <svg
        height={HEIGHT}
        role="img"
        aria-label={`${scale.label} of each version on the held-out set`}
      >
        {ticks.map((tick) => (
          <g key={tick} className="chart-grid">
            <line x1="0" x2="100%" y1={y(tick)} y2={y(tick)} />
            <text x={-8} y={y(tick)} textAnchor="end" dy="0.32em">
              {scale.tick(tick)}
            </text>
          </g>
        ))}
        {line.slice(1).map((to, i) => (
          <line
            key={to.version}
            className="chart-line"
            x1={line[i].x}
            y1={y(line[i].value)}
            x2={to.x}
            y2={y(to.value)}
          />
        ))}
        {placed.map((p) => (
          <g key={p.version} className={`chart-point status-${p.status}`}>
            <circle className="dot" cx={p.x} cy={y(p.value)} r={5} />
            <circle className="reach" cx={p.x} cy={y(p.value)} r={16}>
              <title>{`Version ${String(p.version)}, ${STATUS_WORDS[p.status].toLowerCase()}: ${scale.show(p.value)}`}</title>
            </circle>
            {p.status === "current" && (
              <text
                className="chart-value"
                x={p.x}
                y={y(p.value)}
                dx={12}
                dy="0.32em"
              >
                {scale.show(p.value)}
              </text>
            )}
            <text x={p.x} y={HEIGHT - 8} textAnchor="middle">
              {p.status === "current"
                ? `v${String(p.version)} current`
                : `v${String(p.version)}`}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

function Key({ shown }: Readonly<{ shown: Point[] }>) {
  const statuses = (["kept", "rolled_back", "tried"] as const).filter(
    (status) =>
      shown.some((point) =>
        status === "kept" ? inLine(point) : point.status === status,
      ),
  );
  return (
    <figcaption className="chart-key">
      {statuses.map((status) => (
        <span key={status} className={`chart-point status-${status}`}>
          <svg width="12" height="12" aria-hidden="true">
            <circle className="dot" cx="6" cy="6" r="5" />
          </svg>{" "}
          {STATUS_WORDS[status]}
        </span>
      ))}
    </figcaption>
  );
}

export function VersionChart({
  versions,
}: Readonly<{ versions: VersionRow[] }>) {
  const shown = points(versions);
  if (shown.length === 0)
    return (
      <p className="muted">
        No version has held-out scores from a round yet. The first round
        evaluates the current version.
      </p>
    );
  return (
    <figure className="chart">
      <MeasureChart shown={shown} scale={ACCURACY} />
      <MeasureChart shown={shown} scale={GRADE} />
      <Key shown={shown} />
      <table className="sr-only" aria-label="Versions on the charts">
        <thead>
          <tr>
            <th>Version</th>
            <th>Status</th>
            <th>Accuracy</th>
            <th>Grade</th>
          </tr>
        </thead>
        <tbody>
          {shown.map(({ version, status, measures }) => (
            <tr key={version}>
              <td>Version {version}</td>
              <td>{STATUS_WORDS[status]}</td>
              <td>{percent(measures.accuracy)}</td>
              <td>{grade(measures.grade)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
