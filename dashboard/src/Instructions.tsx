import type { ComponentProps } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** A link's text alone, since instructions lead nowhere. */
function Text({ children }: Readonly<ComponentProps<"a">>) {
  return <>{children}</>;
}

/** An agent's instructions, which are in markdown, as formatted text. */
export function Instructions({ text }: Readonly<{ text: string }>) {
  return (
    <div className="instructions">
      <Markdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        disallowedElements={["img"]}
        components={{ a: Text }}
      >
        {text}
      </Markdown>
    </div>
  );
}
