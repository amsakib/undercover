import { useCallback, useEffect, useState } from "react";
import { Activity } from "./Activity";
import {
  api,
  POLL_MS,
  type Claim,
  type Policy,
  type Status,
  type Step,
} from "./api";
import { ContextUsed } from "./ContextUsed";
import { DecisionPanel } from "./DecisionPanel";
import { PageHeader } from "./PageHeader";
import { ClaimBadge } from "./StatusBadge";
import { label, money } from "./format";
import { SentBack } from "./SentBack";
import { SignOff } from "./SignOff";
import { ClaimStopResume } from "./StopResume";

function PolicyPanel({ policy }: Readonly<{ policy: Policy }>) {
  return (
    <section className="panel">
      <h2>Policy</h2>
      <dl>
        <dt>Policy</dt>
        <dd className="mono">{policy.policy_id}</dd>
        <dt>Plan</dt>
        <dd>{label(policy.plan)}</dd>
        <dt>Add-ons</dt>
        <dd>
          {policy.add_ons.length
            ? policy.add_ons.map(label).join(", ")
            : "None"}
        </dd>
        <dt>Bought</dt>
        <dd className="mono">{policy.purchased_on}</dd>
        <dt>Trip</dt>
        <dd>
          {policy.trip.destination},{" "}
          <span className="mono">
            {policy.trip.departs_on} to {policy.trip.returns_on}
          </span>
        </dd>
        <dt>Trip cost</dt>
        <dd className="mono">{money(policy.trip.trip_cost)}</dd>
        <dt>Travelers</dt>
        <dd>{policy.travelers.join(", ")}</dd>
      </dl>
    </section>
  );
}

function ClaimPanel({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <section className="panel">
      <h2>{claim.summary}</h2>
      <p className="muted">
        {label(claim.claim_type)} · {claim.incident_location} · incident{" "}
        <span className="mono">{claim.incident_date}</span> · submitted{" "}
        <span className="mono">{claim.submitted_on}</span>
      </p>
      <p className="story">{claim.story}</p>
      <h3>Items claimed</h3>
      <table>
        <tbody>
          {claim.items.map((item) => (
            <tr key={item.description}>
              <td>{item.description}</td>
              <td>{label(item.category)}</td>
              <td className="num mono">{money(item.amount)}</td>
            </tr>
          ))}
          <tr className="total">
            <td colSpan={2}>Total claimed</td>
            <td className="num mono">{money(claim.amount_claimed)}</td>
          </tr>
        </tbody>
      </table>
      <h3>Documents</h3>
      {claim.documents.map((doc) => (
        <article className="document" key={doc.name}>
          <h4>{doc.name}</h4>
          <p>{doc.content}</p>
        </article>
      ))}
    </section>
  );
}

/** What a claim waits for, and the handler's part in it. */
function Waiting({
  claim,
  onAnswered,
}: Readonly<{ claim: Claim; onAnswered: (claim: Claim) => void }>) {
  if (claim.evaluation_id !== null)
    return (
      <p className="panel muted">
        A copy worked by{" "}
        <a href={`#/scoreboard/${String(claim.evaluation_id)}`}>
          evaluation {claim.evaluation_id}
        </a>
        . Nobody signs off an evaluation&apos;s copies.
      </p>
    );
  if (claim.status === "awaiting_signoff")
    return <SignOff claim={claim} onAnswered={onAnswered} />;
  if (claim.status === "sent_back")
    return (
      <p className="panel muted">
        Sent back to the agent. If the agent doesn&apos;t pick it up, the next
        dispatch will.
      </p>
    );
  if (claim.status === "stopped")
    return (
      <p className="panel muted">
        Stopped by a handler, with its progress kept. New dispatches leave it
        alone until it&apos;s resumed.
      </p>
    );
  return null;
}

/** Where nothing more happens to a claim by itself. */
const SETTLED: Status[] = ["decided", "needs_handler"];

const PURPOSE =
  "The claim, what the agent looked up and did, and its decision.";

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const [claim, setClaim] = useState<Claim | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [missing, setMissing] = useState(false);

  const load = useCallback(() => {
    api
      .claim(claimId)
      .then((result) => {
        setClaim(result);
        return api.steps(claimId);
      })
      .then(setSteps)
      .catch(() => {
        setMissing(true);
      });
  }, [claimId]);

  useEffect(load, [load]);

  const policyId = claim?.policy_id;
  useEffect(() => {
    if (policyId) void api.policy(policyId).then(setPolicy);
  }, [policyId]);

  const status = claim?.status;
  useEffect(() => {
    if (!status || SETTLED.includes(status)) return;
    const timer = setInterval(load, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [status, load]);

  const header = (
    <PageHeader
      title={<span className="mono">{claimId}</span>}
      purpose={PURPOSE}
    >
      {claim && <ClaimBadge status={claim.status} />}
      {claim?.evaluation_id === null && (
        <ClaimStopResume claim={claim} onAsked={load} />
      )}
      {claim && claim.attempts > 0 && (
        <span className="muted">
          Failed {claim.attempts} {claim.attempts === 1 ? "time" : "times"}
        </span>
      )}
    </PageHeader>
  );
  if (missing && !claim)
    return (
      <>
        {header}
        <section className="panel">
          <p>There is no claim {claimId}.</p>
          <a href="#/">Back to the queue</a>
        </section>
      </>
    );
  if (!claim)
    return (
      <>
        {header}
        <p className="panel muted">Loading {claimId}.</p>
      </>
    );

  return (
    <>
      <a href="#/">Back to the queue</a>
      {header}
      <div className="claim-grid">
        <div className="column">
          <DecisionPanel claim={claim} />
          <Waiting claim={claim} onAnswered={setClaim} />
          <SentBack decisions={claim.sent_back} />
          <ClaimPanel claim={claim} />
        </div>
        <div className="column">
          {policy && <PolicyPanel policy={policy} />}
          <ContextUsed steps={steps} />
          <Activity steps={steps} working={claim.status === "in_progress"} />
        </div>
      </div>
    </>
  );
}
