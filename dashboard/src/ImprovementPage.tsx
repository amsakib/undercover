import { useCallback, useEffect, useState } from "react";
import {
  api,
  POLL_MS,
  type Configuration,
  type Recipe,
  type Round,
} from "./api";
import { AgentHeader } from "./AgentHeader";
import { ConfirmDialog } from "./ConfirmDialog";
import { useHandler } from "./handler";
import { PageState } from "./PageState";
import { Icon } from "./icons";
import { RecipeVersions } from "./RecipeVersions";
import { RoundList } from "./RoundList";
import { RoundPanel } from "./RoundPanel";
import { Lines, PanelSkeleton, Skeleton } from "./Skeleton";
import { useAction } from "./useAction";
import { VersionChart } from "./VersionChart";

const ENDED = new Set(["finished", "stopped"]);
const CHARTS = "Each version on claims it has never seen";

interface Loaded {
  rounds: Round[];
  configuration: Configuration;
  recipes: Recipe[];
}

function useImprovement() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(
    () =>
      Promise.all([api.rounds(), api.configuration(), api.recipes()])
        .then(([rounds, configuration, recipes]) => {
          setLoaded({ rounds, configuration, recipes });
          setFailed(false);
        })
        .catch(() => {
          setFailed(true);
        }),
    [],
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

/** Starting a round, or stopping the open one. Each dialog keeps what it asked about,
 * as the page reads the round's new state before the request is answered. */
function RoundActions({
  open,
  onChange,
}: Readonly<{ open: Round | undefined; onChange: () => Promise<void> }>) {
  const handler = useHandler();
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState<Round | null>(null);
  const { busy, failed, send, forget } = useAction();
  const refused = handler?.approval_refused ?? null;

  const close = () => {
    forget();
    setStarting(false);
    setStopping(null);
  };
  const ask = (request: () => Promise<unknown>) => {
    send("ask", async () => {
      await request();
      await onChange();
      close();
    });
  };
  const sending = {
    busy: busy !== null,
    problem: failed?.reason,
    onCancel: close,
  };

  return (
    <>
      {open ? (
        <button
          type="button"
          className="danger"
          disabled={refused !== null}
          onClick={() => {
            setStopping(open);
          }}
        >
          <Icon name="stop" />
          Stop round
        </button>
      ) : (
        <button
          type="button"
          className="primary"
          disabled={refused !== null}
          onClick={() => {
            setStarting(true);
          }}
        >
          <Icon name="start" />
          Start a round
        </button>
      )}
      {refused && <p className="muted">{refused}.</p>}
      <ConfirmDialog
        {...sending}
        open={starting}
        title="Start a round?"
        confirm="Start a round"
        working="Starting"
        onConfirm={() => {
          ask(() => api.startRound());
        }}
      >
        The improver evaluates the current version if it needs to, then proposes
        a change for you to approve or reject. The round spends up to its
        spending limit.
      </ConfirmDialog>
      <ConfirmDialog
        {...sending}
        open={stopping !== null}
        title={`Stop round ${String(stopping?.round_id ?? "")}?`}
        confirm="Stop round"
        working="Stopping"
        danger
        onConfirm={() => {
          if (stopping) ask(() => api.stopRound(stopping.round_id));
        }}
      >
        The round starts no more claims and records nothing more. A version it
        hasn&apos;t decided on yet is rolled back.
      </ConfirmDialog>
    </>
  );
}

export function ImprovementPage() {
  const { loaded, failed, load } = useImprovement();
  const open = loaded?.rounds.find((r) => !ENDED.has(r.stage));
  const header = (
    <AgentHeader tab="improvement">
      {loaded && <RoundActions open={open} onChange={load} />}
    </AgentHeader>
  );
  if (!loaded)
    return (
      <>
        {header}
        {failed ? (
          <PageState>
            The rounds didn&apos;t load. Check that the backend is running, then
            refresh the page.
          </PageState>
        ) : (
          <Skeleton label="Loading the rounds">
            <PanelSkeleton>
              <Lines />
            </PanelSkeleton>
            <PanelSkeleton title={CHARTS}>
              <Lines />
              <Lines />
            </PanelSkeleton>
          </Skeleton>
        )}
      </>
    );
  const { rounds, configuration, recipes } = loaded;
  return (
    <>
      {header}
      {failed && (
        <PageState>
          The page couldn&apos;t refresh. It shows what it last loaded and tries
          again every few seconds.
        </PageState>
      )}
      {open ? (
        <RoundPanel round={open} onChange={load} />
      ) : (
        <section className="panel" aria-label="The open round">
          <h2>No round is open</h2>
          <p className="muted">
            {rounds.length === 0
              ? "No rounds yet. Start a round to have the improver evaluate the current version and propose a better one."
              : "Start a round to have the improver propose another change."}
          </p>
        </section>
      )}
      <section className="panel">
        <h2>{CHARTS}</h2>
        <VersionChart versions={configuration.versions} />
      </section>
      {rounds.length > 0 && (
        <section className="panel">
          <h2>Rounds so far</h2>
          <RoundList rounds={rounds} />
        </section>
      )}
      <section className="panel">
        <h2>The improver&apos;s recipe</h2>
        <RecipeVersions recipes={recipes} />
      </section>
    </>
  );
}
