import { useState } from "react";
import { BusyButton } from "../BusyButton";

const PLACEHOLDERS = {
  ready: "Ask the Copilot",
  sending: "The Copilot is working",
  working: "The Copilot is working",
  waiting: "Please answer the confirmation first",
};

export function MessageBox({
  state,
  onSend,
}: Readonly<{
  state: keyof typeof PLACEHOLDERS;
  onSend: (message: string) => Promise<boolean>;
}>) {
  const [text, setText] = useState("");
  const off = state !== "ready";

  const send = () => {
    const message = text.trim();
    if (off || !message) return;
    void onSend(message).then((sent) => {
      if (sent) setText("");
    });
  };

  return (
    <form
      className="copilot-box"
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      <textarea
        aria-label="Ask the Copilot"
        placeholder={PLACEHOLDERS[state]}
        rows={2}
        disabled={off}
        value={off ? "" : text}
        onChange={(event) => {
          setText(event.target.value);
        }}
        onKeyDown={(event) => {
          const { key, shiftKey, nativeEvent } = event;
          if (key !== "Enter" || shiftKey || nativeEvent.isComposing) return;
          event.preventDefault();
          send();
        }}
      />
      <BusyButton
        type="submit"
        busy={state === "sending"}
        working="Sending"
        disabled={off || text.trim() === ""}
      >
        Send
      </BusyButton>
    </form>
  );
}
