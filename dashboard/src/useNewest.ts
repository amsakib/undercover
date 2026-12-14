import { useCallback, useRef } from "react";

/** Takes what each read of the same thing finds, except one that a later read
 * overtook: its news is older than what the page shows. */
export function useNewest() {
  const asked = useRef(0);
  const taken = useRef(0);
  return useCallback(
    async <T>(read: Promise<T>, take: (found: T) => void): Promise<void> => {
      asked.current += 1;
      const turn = asked.current;
      const found = await read;
      if (turn < taken.current) return;
      taken.current = turn;
      take(found);
    },
    [],
  );
}
