import { useState } from "react";
import { api, type Claim } from "./api";
import { BusyButton } from "./BusyButton";
import { money } from "./format";
import { useHandler } from "./handler";
import { useAction } from "./useAction";

const NOTE_LIMIT = 1000;

const PROBLEMS = {
  sign_off: "The sign-off did not go through",
  send_back: "The claim was not sent back",
};

/** A note on what to look at again, which sends the claim back to the agent. */
function SendBack({
  disabled,
  busy,
  onSend,
}: Readonly<{
  disabled: boolean;
  busy: boolean;
  onSend: (note: string) => void;
}>) {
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
          <BusyButton
            type="submit"
            icon="send_back"
            busy={busy}
            working="Sending back"
            disabled={disabled || note.trim() === ""}
          >
            Send back
          </BusyButton>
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
}: Readonly<{ claim: Claim; onAnswered: (claim: Claim) => Promise<void> }>) {
  const handler = useHandler();
  const { busy, failed, send } = useAction<keyof typeof PROBLEMS>();
  const payout = claim.decision?.payout ?? 0;
  const held = claim.decision?.hold_reason ?? null;
  const refused = handler?.approval_refused ?? null;
  const disabled = !handler || refused !== null || busy !== null;

  return (
    <section className="signoff" aria-label="Sign-off">
      <h3>Sign-off needed</h3>
      <p>
        {held
          ? `The Gateway refused the payment: ${held}.`
          : "The payout is over the limit the agent may pay alone."}{" "}
        Signing off pays it.
      </p>
      <BusyButton
        className="primary"
        icon="sign_off"
        busy={busy === "sign_off"}
        working="Signing off"
        disabled={disabled}
        onClick={() => {
          send("sign_off", () => api.signOff(claim.claim_id).then(onAnswered));
        }}
      >
        Sign off {money(payout)}
        {handler && !refused && ` as ${handler.name}`}
      </BusyButton>
      <SendBack
        disabled={disabled}
        busy={busy === "send_back"}
        onSend={(note) => {
          send("send_back", () =>
            api.sendBack(claim.claim_id, note).then(onAnswered),
          );
        }}
      />
      {refused && <p className="muted">{refused}</p>}
      {failed && (
        <p className="error" role="alert">
          {PROBLEMS[failed.what]}: {failed.reason}
        </p>
      )}
    </section>
  );
}
