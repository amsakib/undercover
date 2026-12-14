import { useCallback, useEffect, useState } from "react";
import {
  api,
  POLL_MS,
  type Claim,
  type ClaimWork,
  type Customer,
  type Policy,
  type Read,
  type Status,
  type Step,
} from "./api";
import "./claim.css";
import { ClaimPanel, PolicyPanel } from "./ClaimDetails";
import { DecisionPanel } from "./DecisionPanel";
import { date, money } from "./format";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { SentBack } from "./SentBack";
import { Line, Lines, PanelSkeleton, Skeleton } from "./Skeleton";
import { Sources } from "./Sources";
import { ClaimBadge } from "./StatusBadge";
import { ClaimStopResume } from "./StopResume";
import { Timeline } from "./Timeline";
import { useNewest } from "./useNewest";

/** Why nothing happens to a claim for now. */
function Waiting({ claim }: Readonly<{ claim: Claim }>) {
  if (claim.evaluation_id !== null)
    return (
      <p className="panel muted">
        A copy worked by{" "}
        <a href={`#/performance/${String(claim.evaluation_id)}`}>
          evaluation {claim.evaluation_id}
        </a>
        . Nobody signs off an evaluation&apos;s copies.
      </p>
    );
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

/** A claim with the agent's steps and time on it, read again until it's settled. */
function useClaim(claimId: string) {
  const [claim, setClaim] = useState<Claim | null>(null);
  const [steps, setSteps] = useState<Read<Step[]>>("loading");
  const [work, setWork] = useState<ClaimWork | null>(null);
  const [missing, setMissing] = useState(false);

  const newest = useNewest();

  const load = useCallback(
    () =>
      newest(api.claim(claimId), setClaim)
        .then(async () => {
          await Promise.all([
            api.steps(claimId).then(setSteps, () => {
              setSteps((had) => (had === "loading" ? "failed" : had));
            }),
            api.claimWork(claimId).then(setWork, () => undefined),
          ]);
        })
        .catch(() => {
          setMissing(true);
        }),
    [claimId, newest],
  );

  const answered = useCallback(
    (found: Claim) => newest(Promise.resolve(found), setClaim),
    [newest],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const status = claim?.status;
  useEffect(() => {
    if (!status || SETTLED.includes(status)) return;
    const timer = setInterval(() => void load(), POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [status, load]);

  return { claim, answered, steps, work, missing, load };
}

/** The customer and the policy a claim is on. */
function useHolder(claim: Claim | null) {
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [policy, setPolicy] = useState<Read<Policy>>("loading");
  const customerId = claim?.customer_id;
  const policyId = claim?.policy_id;

  useEffect(() => {
    if (customerId) api.customer(customerId).then(setCustomer, () => undefined);
  }, [customerId]);
  useEffect(() => {
    if (policyId)
      api.policy(policyId).then(setPolicy, () => {
        setPolicy("failed");
      });
  }, [policyId]);

  return { customer, policy };
}

function About({
  claim,
  customer,
}: Readonly<{ claim: Claim; customer: Customer | null }>) {
  return (
    <>
      {customer && `${customer.name} · `}
      <span className="mono">{claim.claim_id}</span> ·{" "}
      {money(claim.amount_claimed)} claimed · Incident{" "}
      {date(claim.incident_date)} · Submitted {date(claim.submitted_on)}
    </>
  );
}

function ClaimHeader({
  claim,
  customer,
  onAsked,
}: Readonly<{
  claim: Claim;
  customer: Customer | null;
  onAsked: () => Promise<void>;
}>) {
  return (
    <PageHeader
      title={claim.summary}
      purpose={<About claim={claim} customer={customer} />}
    >
      {claim.attempts > 0 && (
        <span className="muted">
          Failed {claim.attempts} {claim.attempts === 1 ? "time" : "times"}
        </span>
      )}
      <ClaimBadge status={claim.status} />
      {claim.evaluation_id === null && (
        <ClaimStopResume claim={claim} onAsked={onAsked} />
      )}
    </PageHeader>
  );
}

function ClaimSkeleton({ claimId }: Readonly<{ claimId: string }>) {
  return (
    <Skeleton label={`Loading ${claimId}`}>
      <PanelSkeleton title="Decision">
        <p className="payout">
          <Line width="25%" />
        </p>
        <Lines />
      </PanelSkeleton>
      <PanelSkeleton title="The claim">
        <Lines />
        <Lines />
      </PanelSkeleton>
    </Skeleton>
  );
}

/** A claim beside its policy and timeline, each of which loads on its own. */
export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const { claim, answered, steps, work, missing, load } = useClaim(claimId);
  const { customer, policy } = useHolder(claim);
  return (
    <>
      <a href="#/">Back to claims</a>
      {claim ? (
        <ClaimHeader claim={claim} customer={customer} onAsked={load} />
      ) : (
        <PageHeader
          title={claimId}
          purpose="The claim, its decision and the agent's work on it."
        />
      )}
      {!claim && missing ? (
        <PageState>
          Claim {claimId} didn&apos;t load. Check its id, and that the backend
          is running.
        </PageState>
      ) : (
        <div className="claim-grid">
          <div className="column">
            {claim ? (
              <>
                <DecisionPanel claim={claim} onAnswered={answered} />
                <Waiting claim={claim} />
                <SentBack decisions={claim.sent_back} />
                <ClaimPanel claim={claim} />
              </>
            ) : (
              <ClaimSkeleton claimId={claimId} />
            )}
          </div>
          <div className="column">
            <PolicyPanel policy={policy} />
            <Timeline claim={claim} steps={steps} work={work} />
            {Array.isArray(steps) && <Sources steps={steps} />}
          </div>
        </div>
      )}
    </>
  );
}
