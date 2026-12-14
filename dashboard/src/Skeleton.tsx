import { useEffect, useState, type ReactNode } from "react";

const WAIT_MS = 150;

/** Gray blocks in the shape of what is loading. They take up their room at once but
 * show only after a moment, so a fast load doesn't flicker. A screen reader hears the
 * label in their place. */
export function Skeleton({
  label,
  children,
}: Readonly<{ label: string; children: ReactNode }>) {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => {
      setShown(true);
    }, WAIT_MS);
    return () => {
      clearTimeout(timer);
    };
  }, []);
  return (
    <div role="status" style={{ visibility: shown ? undefined : "hidden" }}>
      <span className="sr-only">{label}</span>
      <div className="column" aria-hidden="true">
        {children}
      </div>
    </div>
  );
}

/** A word or a line of text to come. */
export function Line({ width = "100%" }: Readonly<{ width?: string }>) {
  return <span className="skeleton-line" style={{ width }} />;
}

/** A table's rows to come, each with a title, a note under it and a figure. */
export function Rows({ count = 4 }: Readonly<{ count?: number }>) {
  return [...Array(count).keys()].map((row) => (
    <div key={row} className="skeleton-row">
      <div>
        <Line width="60%" />
        <Line width="35%" />
      </div>
      <Line />
    </div>
  ));
}

/** A panel to come, under its title where that's already known. */
export function PanelSkeleton({
  title,
  children,
}: Readonly<{ title?: string; children: ReactNode }>) {
  return (
    <div className="panel">
      <h2>{title ?? <Line width="30%" />}</h2>
      {children}
    </div>
  );
}

/** A paragraph to come. */
export function Lines() {
  return (
    <div className="skeleton-lines">
      <Line />
      <Line width="90%" />
      <Line width="55%" />
    </div>
  );
}
