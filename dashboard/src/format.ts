import type { EvalSet, RunStatus, Status } from "./api";

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

export function money(amount: number): string {
  return usd.format(amount);
}

/** A day, such as 2026-07-20, which is the same day in every time zone. */
export function date(day: string): string {
  return new Date(day).toLocaleDateString("en-US", {
    dateStyle: "medium",
    timeZone: "UTC",
  });
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

/** A time on a 24-hour clock, such as 09:05:02. */
export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", { hourCycle: "h23" });
}

/** The day a moment falls on, where the reader is. */
export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", { dateStyle: "medium" });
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

/** What a model's work cost, which is often less than a cent. */
export function cost(amount: number): string {
  return amount > 0 && amount < 0.01 ? "under $0.01" : money(amount);
}

/** A model's id without its provider. */
export function modelName(id: string): string {
  return id.slice(id.lastIndexOf("/") + 1);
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
