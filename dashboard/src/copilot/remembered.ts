/** What the sidebar remembers in this browser: whether it's open, and which
 * conversation each handler had open. */

const OPEN = "undercover-copilot";

function conversationKey(handlerId: string): string {
  return `${OPEN}-conversation-${handlerId}`;
}

export function sidebarIsOpen(): boolean {
  return localStorage.getItem(OPEN) !== "collapsed";
}

export function rememberSidebar(open: boolean) {
  localStorage.setItem(OPEN, open ? "open" : "collapsed");
}

export function openConversation(handlerId: string): string | null {
  return localStorage.getItem(conversationKey(handlerId));
}

export function rememberConversation(handlerId: string, id: string | null) {
  if (id) localStorage.setItem(conversationKey(handlerId), id);
  else localStorage.removeItem(conversationKey(handlerId));
}
