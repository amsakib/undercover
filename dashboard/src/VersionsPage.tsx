import { useEffect, useState } from "react";
import {
  api,
  type Configuration,
  type VersionDetail,
  type VersionRow,
} from "./api";
import { AgentHeader } from "./AgentHeader";
import { PageState } from "./PageState";
import { DiffView } from "./DiffView";
import { day, duration, percent } from "./format";
import { Instructions } from "./Instructions";
import { grade } from "./measures";
import { ModelCost, ModelName } from "./ModelFigures";
import { ShowDetail } from "./ShowDetail";
import { PanelSkeleton, Rows, Skeleton } from "./Skeleton";
import { VersionBadge } from "./StatusBadge";
import type { Action } from "./useAction";
import { useDetail } from "./useDetail";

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
      <td className="num">
        <ModelCost amount={held.cost_per_claim} />
      </td>
      <td className="num">{duration(held.seconds_per_claim)}</td>
    </>
  );
}

function VersionChange({ detail }: Readonly<{ detail: VersionDetail }>) {
  const { version } = detail;
  return (
    <section className="panel" aria-label={`Version ${String(version)}`}>
      <h2>What version {version} changed</h2>
      <p>{detail.reason}</p>
      {detail.before ? (
        <>
          <dl>
            <dt>Model</dt>
            <dd>
              <ModelName id={detail.before.model} /> at{" "}
              {detail.before.reasoning_effort} → <ModelName id={detail.model} />{" "}
              at {detail.reasoning_effort}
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

function VersionTable({
  versions,
  ...show
}: Readonly<
  Pick<Action<number>, "busy" | "failed"> & {
    versions: VersionRow[];
    onShow: (version: number) => void;
  }
>) {
  return (
    <table aria-label="Versions">
      <thead>
        <tr>
          <th>Version</th>
          <th>Status</th>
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
        {versions.map((row) => (
          <tr key={row.version}>
            <td className="nowrap">
              <strong>Version {row.version}</strong>
              <div className="muted small">
                <ModelName id={row.model} /> at {row.reasoning_effort}
              </div>
            </td>
            <td>
              <VersionBadge status={row.status} />
            </td>
            <Scores row={row} />
            <td>
              {row.approved_by_name ?? row.proposed_by}
              {row.approved_at && (
                <div className="muted small nowrap">{day(row.approved_at)}</div>
              )}
            </td>
            <td className="num">
              <ShowDetail {...show} version={row.version}>
                Show changes
              </ShowDetail>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The current version's instructions, closed until opened. */
function Current({ version }: Readonly<{ version: VersionRow }>) {
  return (
    <details className="panel closed-panel">
      <summary>
        <h2>Version {version.version}, the current version</h2>
        <span className="muted">
          <ModelName id={version.model} /> at {version.reasoning_effort}
        </span>
      </summary>
      <Instructions text={version.instructions} />
    </details>
  );
}

export function VersionsPage() {
  const [configuration, setConfiguration] = useState<Configuration | null>(
    null,
  );
  const [failed, setFailed] = useState(false);
  const { detail, busy, failed: unread, panel, show } = useDetail(api.version);

  useEffect(() => {
    api
      .configuration()
      .then(setConfiguration)
      .catch(() => {
        setFailed(true);
      });
  }, []);

  const header = <AgentHeader tab="versions" />;
  if (failed)
    return (
      <>
        {header}
        <PageState>
          The versions didn&apos;t load. Check that the backend is running, then
          refresh the page.
        </PageState>
      </>
    );
  if (!configuration)
    return (
      <>
        {header}
        <Skeleton label="Loading the versions">
          <PanelSkeleton title="Every version">
            <Rows />
          </PanelSkeleton>
        </Skeleton>
      </>
    );
  const current = configuration.versions.find(
    (v) => v.version === configuration.current,
  );
  return (
    <>
      {header}
      <section className="panel">
        <h2>Every version</h2>
        <div className="table-wrap">
          <VersionTable
            versions={configuration.versions}
            busy={busy}
            failed={unread}
            onShow={show}
          />
        </div>
      </section>
      {detail && (
        <div className="detail" ref={panel}>
          <VersionChange detail={detail} />
        </div>
      )}
      {current && <Current version={current} />}
    </>
  );
}
