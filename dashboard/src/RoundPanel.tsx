import { useState } from "react";
import { api, type Round } from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { DiffView } from "./DiffView";
import { ModelName } from "./ModelFigures";
import { useHandler } from "./handler";
import { Icon } from "./icons";
import { roundSteps } from "./roundSteps";
import { useAction } from "./useAction";

/** Where a round has got to, in its four steps. */
function Stepper({ round }: Readonly<{ round: Round }>) {
  const tone = round.stage === "awaiting_change" ? "amber" : "blue";
  return (
    <ol className="stepper" aria-label="Where the round has got to">
      {roundSteps(round).map(({ label, state, note }) => (
        <li
          key={label}
          className={
            state === "here" ? `step-here tone-${tone}` : `step-${state}`
          }
          aria-current={state === "here" ? "step" : undefined}
        >
          <strong>{label}</strong>
          {state === "done" && <span className="sr-only">Done</span>}
          {note && <span>{note}</span>}
        </li>
      ))}
    </ol>
  );
}

/** What a round decided about the version it tried, with the recipe to come. */
function Verdict({ round }: Readonly<{ round: Round }>) {
  if (round.verdict === null) return null;
  return (
    <p>
      Version {round.version_tried}:{" "}
      {round.verdict === "kept" ? "kept" : "rolled back"}. {round.why}
      {round.stage === "improver_working" &&
        ". The improver is now looking at its own recipe."}
    </p>
  );
}

function Proposal({ round }: Readonly<{ round: Round }>) {
  const proposal = round.proposal;
  if (!proposal) return null;
  if (proposal.kind === "recipe")
    return (
      <>
        <h3>The improver proposes a new recipe</h3>
        <p>{proposal.reason}</p>
        <DiffView lines={proposal.diff} label="Changes to the recipe" />
      </>
    );
  return (
    <>
      <h3>The improver proposes a new version</h3>
      <p>{proposal.reason}</p>
      <dl>
        <dt>Model</dt>
        <dd>
          <ModelName id={proposal.before.model} /> at{" "}
          {proposal.before.reasoning_effort} → <ModelName id={proposal.model} />{" "}
          at {proposal.reasoning_effort}
        </dd>
      </dl>
      <DiffView lines={proposal.diff} label="Changes to the instructions" />
    </>
  );
}

type Answer = "approve" | "reject";

function Decide({
  round,
  asking,
  onAsk,
  onDone,
}: Readonly<{
  round: Round;
  asking: Answer | null;
  onAsk: (answer: Answer | null) => void;
  onDone: () => Promise<void>;
}>) {
  const handler = useHandler();
  const [reason, setReason] = useState("");
  const { busy, failed, send, forget } = useAction<Answer>();
  const refused = handler?.approval_refused ?? null;
  const what = round.proposal?.kind === "recipe" ? "recipe" : "version";

  const answer = (given: Answer, request: () => Promise<unknown>) => {
    send(given, async () => {
      await request();
      await onDone();
      setReason("");
      onAsk(null);
    });
  };
  const sending = {
    busy: busy !== null,
    problem: failed?.reason,
    onCancel: () => {
      forget();
      onAsk(null);
    },
  };

  return (
    <>
      <div className="actions decide">
        <button
          type="button"
          className="primary"
          disabled={refused !== null}
          onClick={() => {
            onAsk("approve");
          }}
        >
          <Icon name="approve" />
          Approve
        </button>
        <button
          type="button"
          disabled={refused !== null}
          onClick={() => {
            onAsk("reject");
          }}
        >
          <Icon name="decline" />
          Reject
        </button>
        {refused && <span className="muted">{refused}.</span>}
      </div>
      <ConfirmDialog
        {...sending}
        open={asking === "approve"}
        title={`Approve this ${what}?`}
        confirm="Approve"
        working="Approving"
        onConfirm={() => {
          answer("approve", () => api.approve(round.round_id));
        }}
      >
        {what === "version"
          ? "The improver saves it as a new version, evaluates it three times and keeps it only if the rule says so."
          : "The next round follows the new recipe."}
      </ConfirmDialog>
      <ConfirmDialog
        {...sending}
        open={asking === "reject"}
        title={`Reject this ${what}?`}
        confirm="Reject"
        working="Rejecting"
        danger
        disabled={reason.trim() === ""}
        onConfirm={() => {
          answer("reject", () => api.reject(round.round_id, reason.trim()));
        }}
      >
        <label className="field">
          <span>Why? The improver reads this and may propose again.</span>
          <textarea
            aria-label="Reason"
            rows={3}
            value={reason}
            onChange={(e) => {
              setReason(e.target.value);
            }}
          />
        </label>
      </ConfirmDialog>
    </>
  );
}

/** The open round. While a handler answers its proposal it shows the round they were
 * asked about: the backend takes the proposal off the round before it answers. */
export function RoundPanel({
  round: latest,
  onChange,
}: Readonly<{ round: Round; onChange: () => Promise<void> }>) {
  const [asked, setAsked] = useState<{ answer: Answer; round: Round } | null>(
    null,
  );
  const round = asked?.round ?? latest;
  const waiting =
    round.stage === "awaiting_change" || round.stage === "awaiting_recipe";
  return (
    <section className="panel" aria-label="The open round">
      <div className="panel-head">
        <h2>Round {round.round_id}</h2>
        <span className="muted">
          Started by {round.started_by_name ?? round.started_by}, following
          recipe version {round.recipe_version}
        </span>
      </div>
      <Stepper round={round} />
      <Verdict round={round} />
      {waiting && (
        <>
          <Proposal round={round} />
          <Decide
            round={round}
            asking={asked?.answer ?? null}
            onAsk={(answer) => {
              setAsked(answer && { answer, round });
            }}
            onDone={onChange}
          />
        </>
      )}
    </section>
  );
}
