import type { ComponentProps } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { remarkClaimLinks } from "./claimLinks";

/** A link inside the dashboard. Any other is shown as its text, so nothing in an
 * answer leads to an outside address. */
function PageLink({ href, children }: Readonly<ComponentProps<"a">>) {
  return href?.startsWith("#/") ? (
    <a href={href}>{children}</a>
  ) : (
    <>{children}</>
  );
}

/** A table that scrolls on its own when it's wider than the sidebar. */
function ScrollingTable({ children }: Readonly<ComponentProps<"table">>) {
  return (
    <div className="table-wrap">
      <table>{children}</table>
    </div>
  );
}

export function Answer({ text }: Readonly<{ text: string }>) {
  return (
    <div className="copilot-answer">
      <Markdown
        remarkPlugins={[remarkGfm, remarkClaimLinks]}
        skipHtml
        disallowedElements={["img"]}
        components={{ a: PageLink, table: ScrollingTable }}
      >
        {text}
      </Markdown>
    </div>
  );
}
