import { useEffect, useState } from "react";
import { api, NotFound, TURN_POLL_MS, type Conversation } from "../api";
import { openConversation, rememberConversation } from "./remembered";

function said(error: unknown): string {
  return error instanceof Error ? error.message : "Please try again.";
}

function isOpen(conversation: Conversation, id: string | null): boolean {
  return conversation.conversation_id === id;
}

/** The conversation a handler has open, and what they can do with it. It's read
 * once a second while a turn works or while the last read is out of date, and not
 * otherwise. */
export function useConversation(handlerId: string) {
  const [id, setId] = useState(() => openConversation(handlerId));
  const [found, setFound] = useState<Conversation | null>(null);
  const [outOfDate, setOutOfDate] = useState(id !== null);
  const [sending, setSending] = useState<string | null>(null);
  const [answering, setAnswering] = useState<boolean | null>(null);
  const [error, setError] = useState("");

  const conversation = found && isOpen(found, id) ? found : null;
  const last = conversation?.turns.at(-1) ?? null;
  const reading = outOfDate || last?.status === "working";

  const open = (chosen: string | null) => {
    rememberConversation(handlerId, chosen);
    setId(chosen);
    setOutOfDate(chosen !== null);
  };

  useEffect(() => {
    if (!id || !reading) return;
    let current = true;
    const read = () => {
      api
        .conversation(id)
        .then((latest) => {
          if (!current) return;
          setFound(latest);
          setOutOfDate(false);
          setSending(null);
          setAnswering(null);
        })
        .catch((problem: unknown) => {
          if (!current || !(problem instanceof NotFound)) return;
          rememberConversation(handlerId, null);
          setId(null);
          setOutOfDate(false);
          setSending(null);
        });
    };
    read();
    const timer = setInterval(read, TURN_POLL_MS);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [id, reading, handlerId]);

  const choose = (chosen: string | null) => {
    setError("");
    open(chosen);
  };

  /** Send a message, and say whether our app took it. */
  const send = async (message: string): Promise<boolean> => {
    setSending(message);
    setError("");
    try {
      const sent = await (id
        ? api.sendMessage(id, message)
        : api.startConversation(message));
      open(sent.conversation_id);
      return true;
    } catch (problem) {
      setSending(null);
      setError(`Your message wasn't sent: ${said(problem)}`);
      setOutOfDate(id !== null);
      return false;
    }
  };

  const answer = (stepId: number, confirmed: boolean) => {
    if (!id) return;
    setAnswering(confirmed);
    setError("");
    api
      .answerConfirmation(id, stepId, confirmed)
      .catch((problem: unknown) => {
        setAnswering(null);
        setError(`Your answer didn't go through: ${said(problem)}`);
      })
      .finally(() => {
        setOutOfDate(true);
      });
  };

  return {
    conversation,
    last,
    loading: id !== null && conversation === null && sending === null,
    sending,
    answering,
    error,
    choose,
    send,
    answer,
  };
}
