import { useState } from "react";
import { api, type Claim } from "./api";
import { money } from "./format";
import { useHandler } from "./handler";
import { Icon } from "./icons";

const NOTE_LIMIT = 1000;

/** A note on what to look at again, which sends the claim back to the agent. */
function SendBack({
  disabled,
  onSend,
}: Readonly<{ disabled: boolean; onSend: (note: string) => void }>) {
  const [note, setNote] = useState("");
  return (
    <details>
      <summary>Or send it back with a note</summary>
      <form
        aria-label="Send back"
        onSubmit={(event) => {
          event.preventDefault();
          onSend(note.trim());
        }}
      >
        <label className="field">
          <span>
            What should the agent look at again? It decides the claim again with
            your note.
          </span>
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
        <div className="actions">
          <button type="submit" disabled={disabled || note.trim() === ""}>
            <Icon name="send_back" />
            Send back
          </button>
          <span className="muted small">
            {note.length} of {NOTE_LIMIT} characters
          </span>
        </div>
      </form>
    </details>
  );
}

/** A handler's answer to a held payout: pay it, or have the agent decide again. */
export function SignOff({
  claim,
  onAnswered,
}: Readonly<{ claim: Claim; onAnswered: (claim: Claim) => void }>) {
  const handler = useHandler();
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
    <section className="signoff" aria-label="Sign-off">
      <h3>Sign-off needed</h3>
      <p>
        {held
          ? `The Gateway refused the payment: ${held}.`
          : "The payout is over the limit the agent may pay alone."}{" "}
        Signing off pays it.
      </p>
      <button
        type="button"
        className="primary"
        disabled={disabled}
        onClick={() => {
          send(api.signOff(claim.claim_id), "The sign-off did not go through");
        }}
      >
        <Icon name="sign_off" />
        Sign off {money(payout)}
        {handler && !refused && ` as ${handler.name}`}
      </button>
      <SendBack
        disabled={disabled}
        onSend={(note) => {
          send(
            api.sendBack(claim.claim_id, note),
            "The claim was not sent back",
          );
        }}
      />
      {refused && <p className="muted">{refused}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
