import { useRef, useState } from "react";

export interface Action<T> {
  /** Which request is on its way. */
  busy: T | null;
  /** Which request failed last, and why. */
  failed: { what: T; reason: string } | null;
  /** Send a request, unless one is on its way. It should end only once the page has
   * its new data, so a button doesn't look ready before then. */
  send: (what: T, request: () => Promise<unknown>) => void;
  forget: () => void;
}

/** The requests that some buttons send, one at a time. */
export function useAction<T extends string | number = string>(): Action<T> {
  const sending = useRef(false);
  const [busy, setBusy] = useState<T | null>(null);
  const [failed, setFailed] = useState<Action<T>["failed"]>(null);

  const send = (what: T, request: () => Promise<unknown>) => {
    if (sending.current) return;
    sending.current = true;
    setBusy(what);
    setFailed(null);
    request()
      .catch((e: unknown) => {
        setFailed({ what, reason: e instanceof Error ? e.message : String(e) });
      })
      .finally(() => {
        sending.current = false;
        setBusy(null);
      });
  };

  return {
    busy,
    failed,
    send,
    forget: () => {
      setFailed(null);
    },
  };
}
