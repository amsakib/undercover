import type { ClaimRow } from "./api";
import { money } from "./format";
import { useHandler } from "./handler";
import { Icon } from "./icons";

/** The payouts that wait for a sign-off, when there are any. */
export function HeldPayouts({ claims }: Readonly<{ claims: ClaimRow[] }>) {
  const refused = useHandler()?.approval_refused ?? null;
  const held = claims.filter((c) => c.status === "awaiting_signoff");
  if (held.length === 0) return null;
  const total = held.reduce((sum, c) => sum + (c.decision?.payout ?? 0), 0);
  return (
    <section className="held" aria-label="Payouts held">
      <Icon name="waiting" size={20} />
      <p>
        <strong>
          {held.length === 1
            ? "1 payout needs a sign-off"
            : `${String(held.length)} payouts need a sign-off`}
        </strong>
        , {money(total)} held.{refused && ` ${refused}.`}
      </p>
      <a className="button" href={`#/claims/${held[0].claim_id}`}>
        Review
      </a>
    </section>
  );
}
