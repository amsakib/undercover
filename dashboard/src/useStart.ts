import { useEffect, useState } from "react";
import { api, type RunSettings } from "./api";

export interface Concurrency {
  settings: RunSettings | null;
  value: number | null;
  setValue: (value: number) => void;
}

function useConcurrency(): Concurrency {
  const [settings, setSettings] = useState<RunSettings | null>(null);
  const [chosen, setValue] = useState<number | null>(null);

  useEffect(() => {
    void api.runSettings().then(setSettings);
  }, []);

  return {
    settings,
    value: chosen ?? settings?.default_concurrency ?? null,
    setValue,
  };
}

export interface Start<T> {
  concurrency: Concurrency;
  message: string;
  failed: boolean;
  submit: (body: (concurrency: number) => T) => void;
}

export function useStart<T>(start: (body: T) => Promise<unknown>): Start<T> {
  const concurrency = useConcurrency();
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);

  const submit = (body: (concurrency: number) => T) => {
    if (concurrency.value === null) return;
    start(body(concurrency.value))
      .then(() => {
        setFailed(false);
        setMessage("started");
      })
      .catch((error: unknown) => {
        setFailed(true);
        setMessage(error instanceof Error ? error.message : String(error));
      });
  };

  return { concurrency, message, failed, submit };
}
