import type { SentBackDecision } from "./api";
import { DecisionRecord } from "./DecisionPanel";
import { dateTime } from "./format";
import { DecisionBadge } from "./StatusBadge";

export function SentBack({
  decisions,
}: Readonly<{ decisions: SentBackDecision[] }>) {
  if (decisions.length === 0) return null;
  return (
    <section className="panel" aria-label="Decisions sent back">
      <h2>Decisions sent back</h2>
      <ol className="sent-back">
        {decisions.map((sent) => (
          <li key={sent.sent_back_id}>
            <div className="panel-head">
              <p className="muted">
                Sent back by {sent.sent_back_by_name ?? sent.sent_back_by} on{" "}
                {dateTime(sent.sent_back_at)}
              </p>
              <DecisionBadge decision={sent.decision.decision} />
            </div>
            <blockquote className="note">{sent.note}</blockquote>
            <DecisionRecord decision={sent.decision} />
          </li>
        ))}
      </ol>
    </section>
  );
}
