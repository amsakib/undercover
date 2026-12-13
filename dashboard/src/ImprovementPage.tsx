import { useCallback, useEffect, useState } from "react";
import {
  api,
  POLL_MS,
  type Configuration,
  type Recipe,
  type Round,
} from "./api";
import "./agent.css";
import { ConfirmDialog } from "./ConfirmDialog";
import { useHandler } from "./handler";
import { Icon } from "./icons";
import { PageHeader } from "./PageHeader";
import { RecipeVersions } from "./RecipeVersions";
import { RoundList } from "./RoundList";
import { RoundPanel } from "./RoundPanel";
import { VersionChart } from "./VersionChart";

const ENDED = new Set(["finished", "stopped"]);

interface Loaded {
  rounds: Round[];
  configuration: Configuration;
  recipes: Recipe[];
}

function useImprovement() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(() => {
    Promise.all([api.rounds(), api.configuration(), api.recipes()])
      .then(([rounds, configuration, recipes]) => {
        setLoaded({ rounds, configuration, recipes });
        setFailed(false);
      })
      .catch(() => {
        setFailed(true);
      });
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [load]);

  return { loaded, failed, load };
}

type Asking = "start" | "stop" | null;

function RoundActions({
  open,
  onChange,
}: Readonly<{ open: Round | undefined; onChange: () => void }>) {
  const handler = useHandler();
  const [asking, setAsking] = useState<Asking>(null);
  const [problem, setProblem] = useState("");
  const refused = handler?.approval_refused ?? null;

  const send = (action: Promise<unknown>) => {
    setAsking(null);
    action
      .then(() => {
        setProblem("");
        onChange();
      })
      .catch((error: unknown) => {
        setProblem(error instanceof Error ? error.message : String(error));
      });
  };

  return (
    <>
      {open ? (
        <button
          type="button"
          className="danger"
          disabled={refused !== null}
          onClick={() => {
            setAsking("stop");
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
            setAsking("start");
          }}
        >
          <Icon name="start" />
          Start a round
        </button>
      )}
      {refused && <p className="muted">{refused}.</p>}
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <ConfirmDialog
        open={asking === "start"}
        title="Start a round?"
        confirm="Start a round"
        onConfirm={() => {
          send(api.startRound());
        }}
        onCancel={() => {
          setAsking(null);
        }}
      >
        The improver evaluates the current version if it needs to, then proposes
        a change for you to approve or reject. The round spends up to its
        spending limit.
      </ConfirmDialog>
      <ConfirmDialog
        open={asking === "stop"}
        title={`Stop round ${String(open?.round_id ?? "")}?`}
        confirm="Stop round"
        danger
        onConfirm={() => {
          if (open) send(api.stopRound(open.round_id));
        }}
        onCancel={() => {
          setAsking(null);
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
    <PageHeader
      title="Improvement"
      purpose="Rounds in which the improver proposes better versions of the claim agent. You approve or reject each proposal, and the rule keeps a version only if it does better on the held-out set."
    >
      {loaded && <RoundActions open={open} onChange={load} />}
    </PageHeader>
  );
  if (!loaded)
    return (
      <>
        {header}
        {failed ? (
          <p className="panel error">
            The rounds didn&apos;t load. Check that the backend is running, then
            refresh the page.
          </p>
        ) : (
          <p className="panel muted">Loading the rounds.</p>
        )}
      </>
    );
  const { rounds, configuration, recipes } = loaded;
  return (
    <>
      {header}
      {failed && (
        <p className="panel error" role="status">
          The page couldn&apos;t refresh. It shows what it last loaded and tries
          again every few seconds.
        </p>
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
        <h2>Held-out scores of each version</h2>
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
