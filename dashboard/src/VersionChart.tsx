import type { VersionRow, VersionStatus } from "./api";
import { percent } from "./format";
import { grade } from "./measures";

const WIDTH = 1040;
const HEIGHT = 240;
const LEFT = 56;
const RIGHT = 56;
const TOP = 16;
const BOTTOM = 40;
const TICKS = [0, 0.25, 0.5, 0.75, 1];
const MAX_GRADE = 3;

const STATUS_WORDS: Record<VersionStatus, string> = {
  current: "Current",
  kept: "Kept",
  rolled_back: "Rolled back",
  tried: "Being tried",
};

interface Point {
  version: number;
  status: VersionStatus;
  accuracy: number;
  grade: number | null;
}

function points(versions: VersionRow[]): Point[] {
  return versions
    .filter((v) => v.scores.held_out.measures)
    .map((v) => {
      const held = v.scores.held_out.measures;
      return {
        version: v.version,
        status: v.status,
        accuracy: held?.accuracy ?? 0,
        grade: held?.grade ?? null,
      };
    })
    .sort((a, b) => a.version - b.version);
}

function ChartLegend() {
  return (
    <figcaption className="chart-legend">
      <span>
        <svg width="12" height="12" aria-hidden="true">
          <circle cx="6" cy="6" r="5" className="legend-shape" />
        </svg>{" "}
        Accuracy, left axis
      </span>
      <span>
        <svg width="12" height="12" aria-hidden="true">
          <rect
            x="2"
            y="2"
            width="8"
            height="8"
            transform="rotate(45 6 6)"
            className="legend-shape"
          />
        </svg>{" "}
        Grade of 3, right axis
      </span>
      {(["current", "kept", "rolled_back"] as const).map((status) => (
        <span key={status} className={`status-${status}`}>
          <svg width="12" height="12" aria-hidden="true">
            <circle cx="6" cy="6" r="5" />
          </svg>{" "}
          {STATUS_WORDS[status]}
        </span>
      ))}
    </figcaption>
  );
}

function y(share: number): number {
  return TOP + (1 - share) * (HEIGHT - TOP - BOTTOM);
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
  const step = (WIDTH - LEFT - RIGHT) / Math.max(shown.length, 1);
  const x = (i: number) => LEFT + step * (i + 0.5);
  return (
    <figure className="chart">
      <svg
        viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
        role="img"
        aria-label="Held-out accuracy and grade of each version"
      >
        {TICKS.map((tick) => (
          <g key={tick} className="chart-grid">
            <line x1={LEFT} x2={WIDTH - RIGHT} y1={y(tick)} y2={y(tick)} />
            <text x={LEFT - 8} y={y(tick)} textAnchor="end" dy="0.32em">
              {percent(tick)}
            </text>
            <text x={WIDTH - RIGHT + 8} y={y(tick)} dy="0.32em">
              {(tick * MAX_GRADE).toFixed(2)}
            </text>
          </g>
        ))}
        {shown.map((p, i) => (
          <g key={p.version} className={`chart-point status-${p.status}`}>
            <circle cx={x(i) - 8} cy={y(p.accuracy)} r={6}>
              <title>{`Version ${String(p.version)} accuracy ${percent(p.accuracy)}`}</title>
            </circle>
            {p.grade !== null && (
              <rect
                x={x(i) + 2}
                y={y(p.grade / MAX_GRADE) - 6}
                width={12}
                height={12}
                transform={`rotate(45 ${String(x(i) + 8)} ${String(y(p.grade / MAX_GRADE))})`}
              >
                <title>{`Version ${String(p.version)} grade ${grade(p.grade)}`}</title>
              </rect>
            )}
            <text x={x(i)} y={HEIGHT - BOTTOM + 18} textAnchor="middle">
              {p.status === "current"
                ? `v${String(p.version)} current`
                : `v${String(p.version)}`}
            </text>
          </g>
        ))}
      </svg>
      <ChartLegend />
      <table className="sr-only" aria-label="Versions on the chart">
        <tbody>
          {shown.map((p) => (
            <tr key={p.version}>
              <td>Version {p.version}</td>
              <td>{STATUS_WORDS[p.status]}</td>
              <td>{percent(p.accuracy)}</td>
              <td>{grade(p.grade)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
