import type { ReactNode } from "react";
import "./agent.css";
import { PageHeader } from "./PageHeader";

const TABS = {
  improvement: {
    name: "Improvement",
    purpose:
      "The improver proposes a better version of the claim agent. You approve or reject it, and it's kept only if it scores better on claims it has never seen.",
  },
  versions: {
    name: "Versions",
    purpose:
      "Every version of the claim agent's instructions, model and reasoning effort. A dispatch always uses the current one.",
  },
};

/** The Agent pages' shared header, with a tab for each page. */
export function AgentHeader({
  tab,
  children,
}: Readonly<{ tab: keyof typeof TABS; children?: ReactNode }>) {
  return (
    <>
      <PageHeader title="Agent" purpose={TABS[tab].purpose}>
        {children}
      </PageHeader>
      <nav className="tabs" aria-label="Agent">
        {Object.entries(TABS).map(([key, { name }]) => (
          <a
            key={key}
            href={`#/agent/${key}`}
            aria-current={key === tab ? "page" : undefined}
          >
            {name}
          </a>
        ))}
      </nav>
    </>
  );
}
