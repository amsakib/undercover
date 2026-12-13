import type { ReactElement } from "react";
import type { CopilotStepKind } from "../api";

export type IconName =
  CopilotStepKind | "copilot" | "new" | "earlier" | "close";

const SHAPES: Record<IconName, ReactElement> = {
  copilot: (
    <>
      <path d="M12 3.5c.6 4.6 2.4 6.4 7 7-4.6.6-6.4 2.4-7 7-.6-4.6-2.4-6.4-7-7 4.6-.6 6.4-2.4 7-7Z" />
      <path d="M19 16v4M17 18h4" />
    </>
  ),
  claims: (
    <>
      <path d="M6 3.5h8l4 4v13H6z" />
      <path d="M9 11h6M9 14.5h6M9 18h3" />
    </>
  ),
  customers: (
    <>
      <circle cx="12" cy="8.5" r="3.75" />
      <path d="M4.5 20c.9-3.9 3.7-5.75 7.5-5.75s6.6 1.85 7.5 5.75" />
    </>
  ),
  work: <path d="M4 19.5V13M9.3 19.5V8M14.7 19.5v-9M20 19.5v-15" />,
  context: (
    <>
      <path d="M12 6.5C10 5 7.5 4.5 4 4.5v13.5c3.5 0 6 .5 8 2 2-1.5 4.5-2 8-2V4.5c-3.5 0-6 .5-8 2Z" />
      <path d="M12 6.5V20" />
    </>
  ),
  memory: <path d="M7 3.5h10v17l-5-4-5 4z" />,
  action: <path d="M13 3 5.5 13.5H11L10 21l8-11h-5.5z" />,
  new: <path d="M12 5v14M5 12h14" />,
  earlier: (
    <>
      <path d="M4 12a8 8 0 1 0 2.6-5.9L4 8.5" />
      <path d="M4 4v4.5h4.5M12 8v4.5l3 1.75" />
    </>
  ),
  close: <path d="m9 5.5 6.5 6.5L9 18.5" />,
};

export function Icon({ name }: Readonly<{ name: IconName }>) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  );
}
