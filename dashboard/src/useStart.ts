import { useState } from "react";
import { api, type RunSettings } from "./api";
import { useAction } from "./useAction";

export interface Concurrency {
  settings: RunSettings | null;
  value: number | null;
  setValue: (value: number) => void;
}

/** Starting some of the agent's work from a dialog: its choices, whether it's open or
 * on its way, and why the last try failed. */
export interface Start<T> {
  concurrency: Concurrency;
  open: boolean;
  setOpen: (open: boolean) => void;
  busy: boolean;
  problem: string | undefined;
  submit: (body: (concurrency: number) => T) => void;
}

export function useStart<T>(
  start: (body: T) => Promise<unknown>,
  onStarted: () => Promise<void>,
): Start<T> {
  const [open, setOpen] = useState(false);
  const [settings, setSettings] = useState<RunSettings | null>(null);
  const [chosen, setValue] = useState<number | null>(null);
  const reading = useAction();
  const starting = useAction();
  const value = chosen ?? settings?.default_concurrency ?? null;

  const submit = (body: (concurrency: number) => T) => {
    if (value === null) return;
    starting.send("start", async () => {
      await start(body(value));
      await onStarted();
      setOpen(false);
    });
  };

  return {
    concurrency: { settings, value, setValue },
    open,
    setOpen: (show) => {
      starting.forget();
      setOpen(show);
      if (show)
        reading.send("settings", () => api.runSettings().then(setSettings));
    },
    busy: starting.busy !== null,
    problem: (starting.failed ?? reading.failed)?.reason,
    submit,
  };
}
