import { cost, modelName } from "./format";

/** A model's cost, rounded, with the exact cost on hover. */
export function ModelCost({ amount }: Readonly<{ amount: number }>) {
  return <span title={`$${amount.toFixed(6)}`}>{cost(amount)}</span>;
}

/** A model without its provider, with its full id on hover. */
export function ModelName({ id }: Readonly<{ id: string }>) {
  return (
    <span className="mono" title={id}>
      {modelName(id)}
    </span>
  );
}
