import { useState } from "react";
import { api, type Claim } from "./api";
import { money } from "./format";
import { Icon } from "./icons";
import { useHandler } from "./handler";

const NOTE_LIMIT = 1000;

export function SignOff({
  claim,
  onAnswered,
}: Readonly<{ claim: Claim; onAnswered: (claim: Claim) => void }>) {
  const handler = useHandler();
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const payout = claim.decision?.payout ?? 0;
  const held = claim.decision?.hold_reason ?? null;
  const refused = handler?.approval_refused ?? null;
  const disabled = !handler || refused !== null;

  const send = (answer: Promise<Claim>, problem: string) => {
    answer.then(onAnswered).catch((e: unknown) => {
      setError(
        e instanceof Error
          ? `${problem}: ${e.message}`
          : `${problem}. Please try again.`,
      );
    });
  };

  return (
    <section className="panel signoff">
      <h2>Sign-off needed</h2>
      <p>
        {held
          ? `The agent approved a payout of ${money(payout)}, and the Gateway refused the payment: ${held}.`
          : `The agent approved a payout of ${money(payout)}, which is over the limit it may pay alone.`}{" "}
        Signing off pays it. Sending it back has the agent decide the claim
        again with your note.
      </p>
      <div className="signoff-form">
        <button
          type="button"
          className="primary"
          disabled={disabled}
          onClick={() => {
            send(
              api.signOff(claim.claim_id),
              "The sign-off did not go through",
            );
          }}
        >
          <Icon name="sign_off" />
          Sign off {money(payout)}
          {handler && !refused && ` as ${handler.name}`}
        </button>
      </div>
      <form
        aria-label="Send back"
        onSubmit={(event) => {
          event.preventDefault();
          send(
            api.sendBack(claim.claim_id, note.trim()),
            "The claim was not sent back",
          );
        }}
      >
        <label className="field">
          <span>What should the agent look at again?</span>
          <textarea
            aria-label="Note to the agent"
            rows={3}
            maxLength={NOTE_LIMIT}
            disabled={disabled}
            value={note}
            onChange={(e) => {
              setNote(e.target.value);
            }}
          />
        </label>
        <div className="signoff-form">
          <button type="submit" disabled={disabled || note.trim() === ""}>
            <Icon name="send_back" />
            Send back
          </button>
          <span className="muted">
            {note.length} of {NOTE_LIMIT} characters
          </span>
        </div>
      </form>
      {refused && <p className="muted">{refused}</p>}
      {error && <p className="error">{error}</p>}
    </section>
  );
}
