import type { ReactNode } from "react";
import { Icon } from "./icons";

/** Why a page can't show something, and what to do. */
export function PageState({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <div className="panel page-state" role="status">
      <Icon name="problem" size={20} />
      <p>{children}</p>
    </div>
  );
}
