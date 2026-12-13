import type { Handler } from "./api";
import "./header.css";
import { Icon, type IconName } from "./icons";
import { UserMenu } from "./UserMenu";

const PAGES: { name: string; href: string; under: string; icon: IconName }[] = [
  { name: "Claims", href: "#/", under: "#/claims/", icon: "claims" },
  {
    name: "Performance",
    href: "#/performance",
    under: "#/performance/",
    icon: "performance",
  },
  {
    name: "Agent",
    href: "#/agent/improvement",
    under: "#/agent/",
    icon: "agent",
  },
];

export function Header({
  hash,
  handler,
  copilotOpen,
  onCopilot,
}: Readonly<{
  hash: string;
  handler: Handler;
  copilotOpen: boolean;
  onCopilot: () => void;
}>) {
  const here = hash || "#/";
  return (
    <header className="topbar">
      <a className="brand" href="#/">
        UnderCover <span className="tagline">Claims</span>
      </a>
      <nav aria-label="Pages">
        {PAGES.map(({ name, href, under, icon }) => (
          <a
            key={href}
            href={href}
            aria-current={
              here === href || here.startsWith(under) ? "page" : undefined
            }
          >
            <Icon name={icon} size={20} />
            {name}
          </a>
        ))}
      </nav>
      <div className="topbar-end">
        <button
          type="button"
          className="copilot-button"
          aria-expanded={copilotOpen}
          onClick={onCopilot}
        >
          <Icon name="copilot" />
          Copilot
        </button>
        <UserMenu key={hash} handler={handler} />
      </div>
    </header>
  );
}
