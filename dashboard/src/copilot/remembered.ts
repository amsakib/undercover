/** What the sidebar remembers in this browser: whether it's open, and which
 * conversation each handler had open. */

const OPEN = "undercover-copilot";

function conversationKey(handlerId: string): string {
  return `${OPEN}-conversation-${handlerId}`;
}

/** There is room for the sidebar beside the page, as copilot.css has it. */
const ROOM = "(min-width: 1201px)";

/** The handler's choice, or open when there's room. */
export function sidebarIsOpen(): boolean {
  const chosen = localStorage.getItem(OPEN);
  return chosen ? chosen === "open" : matchMedia(ROOM).matches;
}

export function rememberSidebar(open: boolean) {
  localStorage.setItem(OPEN, open ? "open" : "closed");
}

export function openConversation(handlerId: string): string | null {
  return localStorage.getItem(conversationKey(handlerId));
}

export function rememberConversation(handlerId: string, id: string | null) {
  if (id) localStorage.setItem(conversationKey(handlerId), id);
  else localStorage.removeItem(conversationKey(handlerId));
}
