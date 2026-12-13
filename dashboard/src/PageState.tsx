import type { ReactNode } from "react";
import { Icon } from "./icons";

/** What a page says while it has nothing else to show: that it's loading, or why
 * it can't show it and what to do. */
export function PageState({
  kind,
  children,
}: Readonly<{ kind: "loading" | "problem"; children: ReactNode }>) {
  return (
    <div className={`panel page-state page-${kind}`} role="status">
      {kind === "problem" ? (
        <Icon name="problem" size={20} />
      ) : (
        <span className="loading-dot" />
      )}
      <p>{children}</p>
    </div>
  );
}
