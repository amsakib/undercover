import { useEffect, useRef, useState } from "react";
import { useAction } from "./useAction";

/** What a row of a table opens under it: read when asked for, then scrolled to, as it
 * can be below the screen. */
export function useDetail<T>(read: (version: number) => Promise<T>) {
  const [detail, setDetail] = useState<T | null>(null);
  const { busy, failed, send } = useAction<number>();
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (detail) panel.current?.scrollIntoView();
  }, [detail]);

  const show = (version: number) => {
    send(version, () => read(version).then(setDetail));
  };

  return { detail, busy, failed, panel, show };
}
