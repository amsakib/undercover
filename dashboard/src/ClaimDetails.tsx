import { Fragment, type ReactNode } from "react";
import type { Claim, Policy, Read } from "./api";
import { date, label, money } from "./format";
import { Line, Skeleton } from "./Skeleton";

const POLICY: [string, (policy: Policy) => ReactNode][] = [
  ["Policy", ({ policy_id }) => <span className="mono">{policy_id}</span>],
  ["Plan", ({ plan }) => label(plan)],
  ["Add-ons", ({ add_ons }) => add_ons.map(label).join(", ") || "None"],
  ["Bought", ({ purchased_on }) => date(purchased_on)],
  ["Trip", ({ trip }) => trip.destination],
  [
    "Dates",
    ({ trip }) => `${date(trip.departs_on)} to ${date(trip.returns_on)}`,
  ],
  [
    "Trip cost",
    ({ trip }) => <span className="figure">{money(trip.trip_cost)}</span>,
  ],
  ["Travelers", ({ travelers }) => travelers.join(", ")],
];

function PolicyRows({ policy }: Readonly<{ policy: Policy | null }>) {
  return (
    <section className="panel">
      <h2>Policy</h2>
      <dl>
        {POLICY.map(([term, value]) => (
          <Fragment key={term}>
            <dt>{term}</dt>
            <dd>{policy ? value(policy) : <Line width="60%" />}</dd>
          </Fragment>
        ))}
      </dl>
    </section>
  );
}

/** The policy a claim is on. Its skeleton has the same rows, so what is under it stays
 * where it is when the policy arrives. */
export function PolicyPanel({ policy }: Readonly<{ policy: Read<Policy> }>) {
  if (policy === "failed")
    return (
      <section className="panel">
        <h2>Policy</h2>
        <p className="error">
          The policy didn&apos;t load. Refresh the page to try again.
        </p>
      </section>
    );
  if (policy === "loading")
    return (
      <Skeleton label="Loading the policy">
        <PolicyRows policy={null} />
      </Skeleton>
    );
  return <PolicyRows policy={policy} />;
}

export function ClaimPanel({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <section className="panel">
      <h2>The claim</h2>
      <p className="muted">
        {label(claim.claim_type)} in {claim.incident_location}
      </p>
      <p className="story">{claim.story}</p>
      <h3>Items claimed</h3>
      <table>
        <tbody>
          {claim.items.map((item) => (
            <tr key={item.description}>
              <td>{item.description}</td>
              <td>{label(item.category)}</td>
              <td className="num">{money(item.amount)}</td>
            </tr>
          ))}
          <tr className="total">
            <td colSpan={2}>Total claimed</td>
            <td className="num">{money(claim.amount_claimed)}</td>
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
