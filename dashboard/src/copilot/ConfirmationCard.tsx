import type { Confirmation } from "../api";
import { BusyButton } from "../BusyButton";
import { money } from "../format";

export function ConfirmationCard({
  confirmation,
  answering,
  onAnswer,
}: Readonly<{
  confirmation: Confirmation;
  /** The answer on its way: whether they confirmed it. */
  answering: boolean | null;
  onAnswer: (confirmed: boolean) => void;
}>) {
  const { claim_id, customer, amount, reason } = confirmation;
  return (
    <section className="copilot-confirmation" aria-label="Confirm the sign-off">
      <h3>Sign off this payout?</h3>
      <p className="payout">{money(amount)}</p>
      <dl>
        <dt>Claim</dt>
        <dd>
          <a className="mono" href={`#/claims/${claim_id}`}>
            {claim_id}
          </a>
        </dd>
        <dt>Customer</dt>
        <dd>{customer}</dd>
        <dt>The agent&apos;s reason</dt>
        <dd>{reason}</dd>
      </dl>
      <div className="actions">
        <BusyButton
          className="primary"
          icon="sign_off"
          busy={answering === true}
          working="Signing off"
          disabled={answering !== null}
          onClick={() => {
            onAnswer(true);
          }}
        >
          Sign off and pay
        </BusyButton>
        <BusyButton
          busy={answering === false}
          working="Canceling"
          disabled={answering !== null}
          onClick={() => {
            onAnswer(false);
          }}
        >
          Cancel
        </BusyButton>
      </div>
    </section>
  );
}
