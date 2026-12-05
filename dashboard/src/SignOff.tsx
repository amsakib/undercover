import { useState } from "react";
import { api, type Claim } from "./api";
import { money } from "./format";
import { useHandler } from "./handler";

export function SignOff({
  claim,
  onSigned,
}: Readonly<{ claim: Claim; onSigned: (claim: Claim) => void }>) {
  const handler = useHandler();
  const [error, setError] = useState("");
  const payout = claim.decision?.payout ?? 0;
  const refused = handler?.approval_refused ?? null;

  const submit = () => {
    api
      .signOff(claim.claim_id)
      .then(onSigned)
      .catch((e: unknown) => {
        setError(
          e instanceof Error
            ? `The sign-off did not go through: ${e.message}`
            : "The sign-off did not go through. Please try again.",
        );
      });
  };

  return (
    <section className="panel signoff">
      <h2>Sign-off needed</h2>
      <p>
        The agent approved a payout of {money(payout)}, which is over the limit
        it may pay alone. Once a handler signs off, the agent pays it.
      </p>
      <div className="signoff-form">
        <button type="button" disabled={!handler || !!refused} onClick={submit}>
          Sign off {money(payout)}
          {handler && !refused && ` as ${handler.name}`}
        </button>
      </div>
      {refused && <p className="muted">{refused}</p>}
      {error && <p className="error">{error}</p>}
    </section>
  );
}
