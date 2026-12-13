import { useCallback, useEffect, useState } from "react";
import { api, POLL_MS, type ClaimRow, type Run } from "./api";
import { PageHeader } from "./PageHeader";
import { ClaimBadge, DecisionBadge } from "./StatusBadge";
import { date, label, money } from "./format";
import { RunPanel } from "./RunPanel";
import { StatusCards } from "./StatusCards";

export function QueuePage() {
  const [claims, setClaims] = useState<ClaimRow[] | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    Promise.all([api.claims(), api.latestDispatch()])
      .then(([rows, latest]) => {
        setClaims(rows);
        setRun(latest);
        setError(false);
      })
      .catch(() => {
        setError(true);
      });
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [load]);

  const header = (
    <PageHeader
      title="Claims queue"
      purpose="Every claim in the order it arrived, with where it stands and what the agent decided. Start a dispatch to have the agent work the waiting claims."
    />
  );
  if (error && !claims)
    return (
      <>
        {header}
        <section className="panel error">
          <p>The backend is not responding.</p>
          <p>
            Check that it is running. The page tries again every few seconds.
          </p>
        </section>
      </>
    );
  if (!claims)
    return (
      <>
        {header}
        <p className="panel muted">Loading the queue.</p>
      </>
    );

  return (
    <>
      {header}
      <StatusCards claims={claims} />
      <RunPanel run={run} onAsked={load} />
      <section className="panel">
        <h2>Claims</h2>
        <div className="table-wrap">
          <table aria-label="Claims queue">
            <thead>
              <tr>
                <th>Claim</th>
                <th>Customer</th>
                <th>Type</th>
                <th>Summary</th>
                <th>Submitted</th>
                <th className="num">Claimed</th>
                <th>Status</th>
                <th>Decision</th>
              </tr>
            </thead>
            <tbody>
              {claims.map((claim) => (
                <tr key={claim.claim_id}>
                  <td>
                    <a className="mono" href={`#/claims/${claim.claim_id}`}>
                      {claim.claim_id}
                    </a>
                  </td>
                  <td>{claim.customer_name}</td>
                  <td>{label(claim.claim_type)}</td>
                  <td>{claim.summary}</td>
                  <td className="nowrap">{date(claim.submitted_on)}</td>
                  <td className="num">{money(claim.amount_claimed)}</td>
                  <td>
                    <ClaimBadge status={claim.status} />
                  </td>
                  <td>
                    {claim.decision ? (
                      <span className="decision-cell">
                        <DecisionBadge decision={claim.decision.decision} />
                        <span className="figure decision-amount">
                          {money(claim.decision.payout)}
                        </span>
                      </span>
                    ) : (
                      <span className="muted">None yet</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
