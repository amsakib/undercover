import type { EvalSet, RunStatus, Status } from "./api";

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

export function money(amount: number): string {
  return usd.format(amount);
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export function time(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function duration(seconds: number): string {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  return minutes ? `${String(minutes)}m ${String(rest)}s` : `${String(rest)}s`;
}

export function cost(amount: number): string {
  return `$${amount.toFixed(4)}`;
}

export function label(value: string): string {
  const words = value.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  awaiting_signoff: "Waiting for sign-off",
  sent_back: "Sent back",
  stopped: "Stopped",
  decided: "Decided",
  needs_handler: "Left for a handler",
};

export function percent(share: number): string {
  return `${String(Math.round(share * 100))}%`;
}

export const EVAL_SET_LABELS: Record<EvalSet, string> = {
  evaluation: "Evaluation set",
  held_out: "Held-out set",
};

export const RUN_STATUS_LABELS: Record<RunStatus, string> = {
  running: "Working",
  finished: "Finished",
  stopped: "Stopped",
};
