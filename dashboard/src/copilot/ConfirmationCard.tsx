import type { Confirmation } from "../api";
import { money } from "../format";
import { Icon } from "../icons";

export function ConfirmationCard({
  confirmation,
  answering,
  onAnswer,
}: Readonly<{
  confirmation: Confirmation;
  answering: boolean;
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
        <button
          type="button"
          className="primary"
          disabled={answering}
          onClick={() => {
            onAnswer(true);
          }}
        >
          <Icon name="sign_off" />
          Sign off and pay
        </button>
        <button
          type="button"
          disabled={answering}
          onClick={() => {
            onAnswer(false);
          }}
        >
          Cancel
        </button>
      </div>
    </section>
  );
}
