import { useEffect, useRef, useState } from "react";
import type { Handler } from "../api";
import { Conversation } from "./Conversation";
import "./copilot.css";
import { EarlierConversations } from "./EarlierConversations";
import { Icon } from "../icons";
import { MessageBox } from "./MessageBox";
import { useConversation } from "./useConversation";

type Chat = ReturnType<typeof useConversation>;

const SUGGESTIONS = [
  "What needs me today?",
  "How did the latest dispatch go?",
  "What does our manual say about unattended baggage?",
];

function Greeting({
  handler,
  onAsk,
}: Readonly<{ handler: Handler; onAsk: (question: string) => void }>) {
  return (
    <div className="copilot-greeting">
      <p className="hello">Hello {handler.name.split(" ")[0]}</p>
      <p className="muted">
        I can look things up, start the agent&apos;s work, and send decisions
        back or sign them off for you.
      </p>
      <ul>
        {SUGGESTIONS.map((question) => (
          <li key={question}>
            <button
              type="button"
              onClick={() => {
                onAsk(question);
              }}
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Keep the newest of a conversation in view as it grows. */
function useNewestInView(shown: string) {
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = list.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [shown]);
  return list;
}

function boxState({ last, sending }: Chat) {
  if (sending !== null || last?.status === "working") return "working";
  return last?.status === "waiting" ? "waiting" : "ready";
}

function Top({
  busy,
  listing,
  onNew,
  onList,
  onCollapse,
}: Readonly<{
  busy: boolean;
  listing: boolean;
  onNew: () => void;
  onList: () => void;
  onCollapse: () => void;
}>) {
  return (
    <header className="copilot-top">
      <h2>
        <Icon name="copilot" /> Copilot
      </h2>
      <button
        type="button"
        className="quiet"
        aria-label="Earlier conversations"
        title="Earlier conversations"
        aria-expanded={listing}
        disabled={busy}
        onClick={onList}
      >
        <Icon name="earlier" />
      </button>
      <button type="button" className="quiet" disabled={busy} onClick={onNew}>
        <Icon name="new" /> New conversation
      </button>
      <button
        type="button"
        className="quiet"
        aria-label="Collapse the Copilot"
        title="Collapse the Copilot"
        onClick={onCollapse}
      >
        <Icon name="close" />
      </button>
    </header>
  );
}

/** The open conversation, or a greeting when there's nothing in it yet. */
function Chatting({
  handler,
  chat,
}: Readonly<{ handler: Handler; chat: Chat }>) {
  const { conversation, sending } = chat;
  if (chat.loading) return <p className="muted">Loading the conversation.</p>;
  if (!conversation && sending === null)
    return (
      <Greeting
        handler={handler}
        onAsk={(question) => {
          void chat.send(question);
        }}
      />
    );
  return (
    <Conversation
      turns={conversation?.turns ?? []}
      sending={sending}
      answering={chat.answering}
      onAnswer={chat.answer}
    />
  );
}

/** What changes as a conversation grows: its latest turn, where that stands and how
 * many steps it has. */
function newest({ conversation, last, sending }: Chat): string {
  return JSON.stringify([
    conversation?.conversation_id,
    last?.turn_id,
    last?.status,
    last?.steps.length,
    sending,
  ]);
}

export function Sidebar({
  handler,
  onCollapse,
}: Readonly<{ handler: Handler; onCollapse: () => void }>) {
  const chat = useConversation(handler.handler_id);
  const [listing, setListing] = useState(false);
  const list = useNewestInView(listing ? "" : newest(chat));
  const choose = (id: string | null) => {
    setListing(false);
    chat.choose(id);
  };

  return (
    <aside className="copilot" aria-label="Copilot">
      <Top
        busy={chat.sending !== null}
        listing={listing}
        onNew={() => {
          choose(null);
        }}
        onList={() => {
          setListing(!listing);
        }}
        onCollapse={onCollapse}
      />
      <div className="copilot-main" ref={list}>
        {listing ? (
          <EarlierConversations onChoose={choose} />
        ) : (
          <Chatting handler={handler} chat={chat} />
        )}
      </div>
      <footer className="copilot-foot">
        {chat.error && (
          <p className="error" role="alert">
            {chat.error}
          </p>
        )}
        <MessageBox
          state={boxState(chat)}
          onSend={(message) => {
            setListing(false);
            return chat.send(message);
          }}
        />
        <p className="muted">
          Signed in as <strong>{handler.name}</strong>
        </p>
      </footer>
    </aside>
  );
}

export function CollapsedTab({ onOpen }: Readonly<{ onOpen: () => void }>) {
  return (
    <button
      type="button"
      className="copilot-tab"
      aria-label="Open the Copilot"
      title="Open the Copilot"
      onClick={onOpen}
    >
      <Icon name="copilot" />
    </button>
  );
}
