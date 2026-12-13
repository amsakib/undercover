import type { Measures, Round, RoundDecision } from "./api";
import { dateTime, percent } from "./format";
import { grade } from "./measures";
import { ModelCost } from "./ModelFigures";
import { RoundBadge } from "./StatusBadge";

const ENDED: Round["stage"][] = ["finished", "stopped"];

function beforeAfter(
  before: Measures | null,
  after: Measures | null,
  show: (m: Measures) => string,
): string {
  const was = before ? show(before) : "None yet";
  return after ? `${was} → ${show(after)}` : was;
}

function decisionLine(d: RoundDecision): string {
  const what = d.kind === "recipe" ? "the recipe" : "the change";
  const verb = d.decision === "approved" ? "Approved" : "Rejected";
  const who = d.decided_by_name ?? d.decided_by;
  const why = d.reason ? `: “${d.reason}”` : "";
  return `${verb} ${what}, ${who}, ${dateTime(d.decided_at)}${why}`;
}

function verdictText(round: Round): string {
  if (round.verdict === null && !ENDED.includes(round.stage))
    return "Not decided yet";
  if (round.verdict === null)
    return round.version_tried === null
      ? "No version tried"
      : "No verdict, the round stopped first";
  const word = round.verdict === "kept" ? "Kept" : "Rolled back";
  return `${word}: ${round.why ?? ""}`;
}

function RoundFacts({ round }: Readonly<{ round: Round }>) {
  return (
    <dl className="round-facts">
      <dt>Started by</dt>
      <dd>
        {round.started_by_name ?? round.started_by},{" "}
        {dateTime(round.started_at)}, with recipe version {round.recipe_version}
      </dd>
      {round.reason && (
        <>
          <dt>Reason</dt>
          <dd>{round.reason}</dd>
        </>
      )}
      <dt>Held-out accuracy</dt>
      <dd className="figure">
        {beforeAfter(round.before, round.after, (m) => percent(m.accuracy))}
      </dd>
      <dt>Held-out grade</dt>
      <dd className="figure">
        {beforeAfter(round.before, round.after, (m) => grade(m.grade))}
      </dd>
      <dt>Verdict</dt>
      <dd>{verdictText(round)}</dd>
      {round.stop_reason && (
        <>
          <dt>Why it stopped</dt>
          <dd>{round.stop_reason}</dd>
        </>
      )}
      <dt>Decisions</dt>
      <dd>
        {round.decisions.length === 0 ? (
          "None"
        ) : (
          <ul className="decisions">
            {round.decisions.map((d) => (
              <li key={d.decision_id}>{decisionLine(d)}</li>
            ))}
          </ul>
        )}
      </dd>
    </dl>
  );
}

/** Every round on a line of its own, which opens to what it found. */
export function RoundList({ rounds }: Readonly<{ rounds: Round[] }>) {
  return (
    <ol className="rounds" aria-label="Rounds">
      {rounds.map((round) => (
        <li key={round.round_id} className="round">
          <details>
            <summary>
              <strong>Round {round.round_id}</strong>
              <RoundBadge round={round} />
              <span>
                {round.version_tried === null
                  ? "No version tried"
                  : `Version ${String(round.version_tried)}`}
              </span>
              {round.before && round.after && (
                <span className="figure">
                  {percent(round.before.accuracy)} →{" "}
                  {percent(round.after.accuracy)} accuracy
                </span>
              )}
              <span className="figure muted round-cost">
                <ModelCost amount={round.cost} />
              </span>
            </summary>
            <RoundFacts round={round} />
          </details>
        </li>
      ))}
    </ol>
  );
}
