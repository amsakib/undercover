import { useCallback, useEffect, useState } from "react";
import { api, POLL_MS, type ClaimRow, type Run } from "./api";
import "./claims.css";
import { ClaimTable } from "./ClaimTable";
import { CLAIM_TABS, tabOf, type ClaimTab } from "./claimTabs";
import { DispatchStrip } from "./DispatchStrip";
import { HeldPayouts } from "./HeldPayouts";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { Line, Rows, Skeleton } from "./Skeleton";
import { StartDispatch } from "./StartDispatch";
import { useNewest } from "./useNewest";

function Tabs({
  claims,
  chosen,
  onChoose,
}: Readonly<{
  claims: ClaimRow[];
  chosen: ClaimTab | null;
  onChoose: (tab: ClaimTab | null) => void;
}>) {
  const tabs = CLAIM_TABS.map(({ tab, label, always }) => ({
    tab,
    label,
    always,
    count: claims.filter((claim) => tabOf(claim) === tab).length,
  })).filter(({ tab, count, always }) => always || count > 0 || tab === chosen);
  return (
    <div className="tabs" role="group" aria-label="Claims by where they stand">
      {[{ tab: null, label: "All", count: claims.length }, ...tabs].map(
        ({ tab, label, count }) => (
          <button
            key={label}
            type="button"
            aria-pressed={tab === chosen}
            onClick={() => {
              onChoose(tab);
            }}
          >
            {label} <span className="count">{count}</span>
          </button>
        ),
      )}
    </div>
  );
}

/** The claims in a tab, of all of them or of the latest dispatch's. */
function Claims({
  claims,
  run,
  onlyRun,
  onAsked,
}: Readonly<{
  claims: ClaimRow[];
  run: Run | null;
  onlyRun: boolean;
  onAsked: () => Promise<void>;
}>) {
  const [tab, setTab] = useState<ClaimTab | null>(null);
  const worked = run?.claims ?? [];
  const inRun = new Set(worked.map((claim) => claim.claim_id));
  const listed = onlyRun ? claims.filter((c) => inRun.has(c.claim_id)) : claims;
  const shown = tab ? listed.filter((claim) => tabOf(claim) === tab) : listed;
  return (
    <section className="panel tabbed-panel" aria-label="Claims">
      <Tabs claims={listed} chosen={tab} onChoose={setTab} />
      {shown.length === 0 ? (
        <p className="muted">
          {tab === "needs_you"
            ? "Nothing needs you right now."
            : "There are no claims here."}
        </p>
      ) : (
        <ClaimTable claims={shown} worked={worked} onAsked={onAsked} />
      )}
    </section>
  );
}

function ClaimsSkeleton() {
  return (
    <Skeleton label="Loading the claims">
      <div className="panel tabbed-panel">
        <div className="tabs">
          {CLAIM_TABS.slice(0, 4).map(({ tab }) => (
            <Line key={tab} width="4.5rem" />
          ))}
        </div>
        <Rows count={6} />
      </div>
    </Skeleton>
  );
}

function useClaims() {
  const [loaded, setLoaded] = useState<{
    claims: ClaimRow[];
    run: Run | null;
  } | null>(null);
  const [failed, setFailed] = useState(false);

  const newest = useNewest();

  const load = useCallback(
    () =>
      newest(Promise.all([api.claims(), api.latestDispatch()]), (found) => {
        const [claims, run] = found;
        setLoaded({ claims, run });
      })
        .then(() => {
          setFailed(false);
        })
        .catch(() => {
          setFailed(true);
        }),
    [newest],
  );

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [load]);

  return { loaded, failed, load };
}

export function ClaimsPage() {
  const { loaded, failed, load } = useClaims();
  const [onlyRun, setOnlyRun] = useState(false);
  return (
    <>
      <PageHeader
        title="Claims"
        purpose="Every claim in the order it arrived. Start a dispatch to have the agent work the waiting ones."
      >
        <StartDispatch onStarted={load} />
      </PageHeader>
      {failed && (
        <PageState>
          The backend is not responding. Check that it is running. The page
          tries again every few seconds.
        </PageState>
      )}
      {!loaded && !failed && <ClaimsSkeleton />}
      {loaded && (
        <>
          <HeldPayouts claims={loaded.claims} />
          {loaded.run && (
            <DispatchStrip
              run={loaded.run}
              onlyRun={onlyRun}
              onOnlyRun={setOnlyRun}
              onAsked={load}
            />
          )}
          <Claims
            claims={loaded.claims}
            run={loaded.run}
            onlyRun={onlyRun}
            onAsked={load}
          />
        </>
      )}
    </>
  );
}
