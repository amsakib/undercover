import { useEffect, useState } from "react";
import {
  api,
  type Configuration,
  type VersionDetail,
  type VersionRow,
} from "./api";
import { DiffView } from "./DiffView";
import { cost, dateTime, duration, percent } from "./format";
import { PageHeader } from "./PageHeader";
import { VersionBadge } from "./StatusBadge";

function grade(value: number | null | undefined): string {
  return value === null || value === undefined
    ? "Not graded"
    : value.toFixed(2);
}

function Scores({ row }: Readonly<{ row: VersionRow }>) {
  const held = row.scores.held_out.measures;
  if (!held)
    return (
      <td colSpan={4} className="muted">
        No held-out runs from a round yet
      </td>
    );
  return (
    <>
      <td className="num">{percent(held.accuracy)}</td>
      <td className="num">{grade(held.grade)}</td>
      <td className="num mono">{cost(held.cost_per_claim)}</td>
      <td className="num mono">{duration(held.seconds_per_claim)}</td>
    </>
  );
}

function VersionChange({ version }: Readonly<{ version: number }>) {
  const [detail, setDetail] = useState<VersionDetail | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api
      .version(version)
      .then(setDetail)
      .catch(() => {
        setFailed(true);
      });
  }, [version]);

  if (failed)
    return (
      <p className="error">
        Version {version} didn&apos;t load. Refresh the page to try again.
      </p>
    );
  if (!detail) return <p className="muted">Loading version {version}.</p>;
  return (
    <section className="panel" aria-label={`Version ${String(version)}`}>
      <h2>What version {version} changed</h2>
      <p>{detail.reason}</p>
      {detail.before ? (
        <>
          <dl>
            <dt>Model</dt>
            <dd className="mono">
              {detail.before.model} at {detail.before.reasoning_effort} →{" "}
              {detail.model} at {detail.reasoning_effort}
            </dd>
          </dl>
          <DiffView lines={detail.diff} label="Changes to the instructions" />
        </>
      ) : (
        <p className="muted">
          Version 1 is the claim agent as it was before the improver.
        </p>
      )}
    </section>
  );
}

export function ConfigurationPage() {
  const [configuration, setConfiguration] = useState<Configuration | null>(
    null,
  );
  const [failed, setFailed] = useState(false);
  const [shown, setShown] = useState<number | null>(null);

  useEffect(() => {
    api
      .configuration()
      .then(setConfiguration)
      .catch(() => {
        setFailed(true);
      });
  }, []);

  const header = (
    <PageHeader
      title="Configuration"
      purpose="The claim agent's instructions, model and reasoning effort, in versions. A dispatch always uses the current version."
    />
  );
  if (failed)
    return (
      <>
        {header}
        <p className="panel error">
          The configuration didn&apos;t load. Check that the backend is running,
          then refresh the page.
        </p>
      </>
    );
  if (!configuration)
    return (
      <>
        {header}
        <p className="panel muted">Loading the configuration.</p>
      </>
    );
  const current = configuration.versions.find(
    (v) => v.version === configuration.current,
  );
  return (
    <>
      {header}
      {current && (
        <section className="panel" aria-label="Current version">
          <div className="panel-head">
            <h2>Version {current.version}, the current version</h2>
            <span className="mono">
              {current.model} at {current.reasoning_effort}
            </span>
          </div>
          <pre className="instructions">{current.instructions}</pre>
        </section>
      )}
      <section className="panel">
        <h2>Every version</h2>
        <div className="table-wrap">
          <table aria-label="Versions">
            <thead>
              <tr>
                <th>Version</th>
                <th>Status</th>
                <th>Model</th>
                <th className="num">Held-out accuracy</th>
                <th className="num">Grade</th>
                <th className="num">Cost per claim</th>
                <th className="num">Time per claim</th>
                <th>Approved by</th>
                <th>
                  <span className="sr-only">Changes</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {configuration.versions.map((row) => (
                <tr key={row.version}>
                  <td className="mono">{row.version}</td>
                  <td>
                    <VersionBadge status={row.status} />
                  </td>
                  <td className="mono">
                    {row.model} at {row.reasoning_effort}
                  </td>
                  <Scores row={row} />
                  <td>
                    {row.approved_by_name && row.approved_at
                      ? `${row.approved_by_name}, ${dateTime(row.approved_at)}`
                      : row.proposed_by}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => {
                        setShown(row.version);
                      }}
                    >
                      Show changes
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {shown !== null && <VersionChange key={shown} version={shown} />}
    </>
  );
}
