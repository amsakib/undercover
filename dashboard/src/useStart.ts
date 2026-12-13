import { useEffect, useState } from "react";
import { api, type RunSettings } from "./api";

export interface Concurrency {
  settings: RunSettings | null;
  value: number | null;
  setValue: (value: number) => void;
}

/** Starting some of the agent's work from a dialog: its choices, whether it's open,
 * and why the last try failed. */
export interface Start<T> {
  concurrency: Concurrency;
  open: boolean;
  setOpen: (open: boolean) => void;
  error: string;
  submit: (body: (concurrency: number) => T) => void;
}

export function useStart<T>(
  start: (body: T) => Promise<unknown>,
  onStarted: () => void,
): Start<T> {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [settings, setSettings] = useState<RunSettings | null>(null);
  const [chosen, setValue] = useState<number | null>(null);
  const value = chosen ?? settings?.default_concurrency ?? null;

  const failed = (e: unknown) => {
    setError(e instanceof Error ? e.message : String(e));
  };

  useEffect(() => {
    if (open) api.runSettings().then(setSettings).catch(failed);
  }, [open]);

  const submit = (body: (concurrency: number) => T) => {
    if (value === null) return;
    start(body(value))
      .then(() => {
        setOpen(false);
        onStarted();
      })
      .catch(failed);
  };

  return {
    concurrency: { settings, value, setValue },
    open,
    setOpen: (show) => {
      setError("");
      setOpen(show);
    },
    error,
    submit,
  };
}
