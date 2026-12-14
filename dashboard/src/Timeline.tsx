import { Fragment, useMemo } from "react";
import type { Claim, ClaimWork, Read, Step } from "./api";
import { clock, day, money } from "./format";
import { Icon, type IconName } from "./icons";
import { ModelCost } from "./ModelFigures";
import { RecordedStep } from "./RecordedStep";
import { WorkTime } from "./RunningTime";
import { PanelSkeleton, Rows, Skeleton } from "./Skeleton";
import { DecisionBadge, type Tone } from "./StatusBadge";
import { operation, timeline, type Entry, type Stage } from "./stages";

const STAGES: Record<Stage, { title: string; icon: IconName; tone?: Tone }> = {
  check: { title: "Security check", icon: "passed" },
  claim: { title: "Read the claim", icon: "document" },
  rules: { title: "Checked the rules", icon: "rules" },
  memory: { title: "Recalled earlier claims", icon: "memory" },
  calculate: { title: "Calculated the payout", icon: "calculate" },
  decide: { title: "Decided", icon: "agent" },
  refused: { title: "Refused", icon: "problem", tone: "red" },
  stopped: { title: "Stopped", icon: "stop", tone: "grey" },
  problem: { title: "Problem", icon: "problem", tone: "red" },
  sent_back: { title: "Sent back", icon: "send_back", tone: "amber" },
  signed_off: { title: "Signed off", icon: "sign_off", tone: "green" },
  paid: { title: "Paid", icon: "paid", tone: "green" },
  saved: { title: "Saved to memory", icon: "memory" },
  other: { title: "Agent", icon: "agent" },
};

const ALWAYS_OPEN: Stage[] = ["refused", "stopped", "problem", "sent_back"];

const READ: Record<string, string> = {
  get_claim: "The claim",
  get_policy: "The policy",
  get_claim_history: "Earlier claims",
};

function unique(words: string[]): string {
  return [...new Set(words)].join(", ");
}

/** What an entry came to, in a line. */
function gist({ stage, steps, record }: Entry): string {
  if (record?.stage === "signed_off") return `By ${record.by}`;
  if (record?.stage === "paid")
    return `${money(record.payment.amount)} by ${record.payment.paid_by}`;
  const of = (kind: Step["kind"]) =>
    steps.filter((step) => step.kind === kind).map((step) => step.text);
  switch (stage) {
    case "check":
      return of("check").at(-1) ?? "";
    case "claim":
      return unique(
        of("tool_call").map((text) => READ[operation(text)] ?? text),
      );
    case "rules":
      return unique(of("lookup"));
    case "memory":
      return unique(of("memory_search"));
    default:
      return "";
  }
}

function Heading({ entry }: Readonly<{ entry: Entry }>) {
  const { stage, record } = entry;
  const said = gist(entry);
  const decision = record?.stage === "decide" ? record.decision : null;
  const title = stage === "decide" && !decision ? "Recorded a decision" : null;
  return (
    <>
      <span className="entry-title">{title ?? STAGES[stage].title}</span>
      <span className="entry-time figure">{clock(entry.at)}</span>
      {decision && (
        <span className="entry-gist">
          <DecisionBadge decision={decision.decision} />{" "}
          {decision.decision === "approve" && money(decision.payout)}
        </span>
      )}
      {said && <span className="entry-gist">{said}</span>}
    </>
  );
}

function TimelineEntry({ entry }: Readonly<{ entry: Entry }>) {
  const { icon, tone } = STAGES[entry.stage];
  const colored = entry.flagged ? "red" : tone;
  return (
    <li className={colored ? `entry tone-${colored}` : "entry"}>
      <span className="entry-icon">
        <Icon name={entry.flagged ? "flagged" : icon} />
      </span>
      {entry.steps.length === 0 ? (
        <div className="entry-head">
          <Heading entry={entry} />
        </div>
      ) : (
        <details open={entry.flagged || ALWAYS_OPEN.includes(entry.stage)}>
          <summary className="entry-head">
            <Heading entry={entry} />
          </summary>
          <ol className="steps">
            {entry.steps.map((step) => (
              <RecordedStep key={step.step_id} step={step} />
            ))}
          </ol>
        </details>
      )}
    </li>
  );
}

/** What happens next on a claim that isn't settled. */
function Next({ status }: Readonly<{ status: Claim["status"] }>) {
  if (status === "in_progress")
    return (
      <li className="entry tone-blue">
        <span className="entry-icon live" />
        <span className="entry-title">Working</span>
      </li>
    );
  if (status === "awaiting_signoff")
    return (
      <li className="entry tone-amber">
        <span className="entry-icon">
          <Icon name="waiting" />
        </span>
        <span className="entry-title">Waiting for a handler</span>
      </li>
    );
  return null;
}

function Entries({ claim, steps }: Readonly<{ claim: Claim; steps: Step[] }>) {
  const entries = useMemo(() => timeline(claim, steps), [claim, steps]);
  return (
    <>
      {entries.length === 0 && (
        <p className="muted">The agent has not worked on this claim yet.</p>
      )}
      <ol className="entries">
        {entries.map((entry, i) => (
          <Fragment key={`${String(i)} ${entry.stage}`}>
            {(i === 0 || day(entries[i - 1].at) !== day(entry.at)) && (
              <li className="entry-day">{day(entry.at)}</li>
            )}
            <TimelineEntry entry={entry} />
          </Fragment>
        ))}
        <Next status={claim.status} />
      </ol>
    </>
  );
}

/** The agent's work on a claim, and the handlers', stage by stage. */
export function Timeline({
  claim,
  steps,
  work,
}: Readonly<{
  claim: Claim | null;
  steps: Read<Step[]>;
  work: ClaimWork | null;
}>) {
  if (!claim || steps === "loading")
    return (
      <Skeleton label="Loading the timeline">
        <PanelSkeleton title="Timeline">
          <Rows />
        </PanelSkeleton>
      </Skeleton>
    );
  return (
    <section className="panel timeline" aria-label="Timeline">
      <div className="panel-head">
        <h2>Timeline</h2>
        {work && (work.seconds > 0 || work.working_since) && (
          <span className="figure muted">
            <WorkTime work={work} /> · <ModelCost amount={work.cost} />
          </span>
        )}
      </div>
      {steps === "failed" ? (
        <p className="error">
          The timeline didn&apos;t load. Refresh the page to try again.
        </p>
      ) : (
        <Entries claim={claim} steps={steps} />
      )}
    </section>
  );
}
