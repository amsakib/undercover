import { useEffect, useState } from "react";
import { api, type ConversationRow } from "../api";
import { dateTime } from "../format";
import { Rows, Skeleton } from "../Skeleton";

export function EarlierConversations({
  onChoose,
}: Readonly<{ onChoose: (id: string) => void }>) {
  const [rows, setRows] = useState<ConversationRow[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    api
      .conversations()
      .then(setRows)
      .catch(() => {
        setError(true);
      });
  }, []);

  if (error)
    return (
      <p className="error">
        Your earlier conversations can&apos;t be read right now.
      </p>
    );
  if (!rows)
    return (
      <Skeleton label="Loading your conversations">
        <Rows />
      </Skeleton>
    );
  if (rows.length === 0)
    return <p className="muted">You have no earlier conversations.</p>;
  return (
    <ul className="copilot-earlier" aria-label="Earlier conversations">
      {rows.map(({ conversation_id, title, started_at }) => (
        <li key={conversation_id}>
          <button
            type="button"
            onClick={() => {
              onChoose(conversation_id);
            }}
          >
            {title}
            <span className="muted">{dateTime(started_at)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
