import type { ChatMemory, Message } from "./types";

/**
 * Past conversations, kept in this browser only.
 *
 * The API is stateless and never sees them as a list: the client owns every conversation. Storage can
 * be full, blocked or edited by hand, so every access is guarded and a failure only means that chats
 * are not remembered.
 */
export interface Chat {
  id: string;
  title: string;
  updatedAt: number;
  messages: Message[];
  /** The server's memory of this chat's older turns, once the chat is long enough to need one. */
  memory?: ChatMemory;
}

const KEY = "altasnim.chats.v1";
const MAX_CHATS = 50;

/** Not crypto.randomUUID: that is missing when the app is opened over plain http from another PC. */
export const newId = () =>
  `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;

/** A turn that was still running when the page closed will never finish. */
function settle(message: Message): Message {
  const { pending, fresh: _fresh, ...rest } = message;
  return pending ? { ...rest, text: "Stopped.", error: true, stopped: true } : rest;
}

export function loadChats(): Chat[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    if (!Array.isArray(raw)) return [];
    return raw
      .filter((c) => c?.id && Array.isArray(c.messages) && c.messages.length > 0)
      .map((c) => ({ ...c, messages: c.messages.map(settle) }));
  } catch {
    return [];
  }
}

/**
 * Save this tab's chats without dropping ones another tab saved in the meantime: for each chat the
 * newest copy wins, and `deleted` keeps a removed chat from coming back.
 */
export function saveChats(chats: Chat[], deleted: ReadonlySet<string>): void {
  const byId = new Map(loadChats().map((c) => [c.id, c]));
  for (const chat of chats) {
    const other = byId.get(chat.id);
    if (!other || other.updatedAt <= chat.updatedAt) byId.set(chat.id, chat);
  }
  let keep = [...byId.values()]
    .filter((c) => !deleted.has(c.id))
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .slice(0, MAX_CHATS);
  // Over the browser's quota: forget the oldest half and try again.
  for (;;) {
    try {
      localStorage.setItem(KEY, JSON.stringify(keep));
      return;
    } catch {
      if (keep.length <= 1) return;
      keep = keep.slice(0, Math.floor(keep.length / 2));
    }
  }
}

/** Newest first, under the headings shown in the sidebar. Empty groups are left out. */
export function groupByDay(chats: Chat[]): { label: string; chats: Chat[] }[] {
  const midnight = new Date();
  midnight.setHours(0, 0, 0, 0);
  const daysAgo = (n: number) => midnight.getTime() - n * 86_400_000;
  const groups = [
    { label: "Today", from: daysAgo(0) },
    { label: "Yesterday", from: daysAgo(1) },
    { label: "Previous 7 days", from: daysAgo(7) },
    { label: "Older", from: -Infinity },
  ].map((g) => ({ ...g, chats: [] as Chat[] }));
  for (const chat of [...chats].sort((a, b) => b.updatedAt - a.updatedAt)) {
    groups.find((g) => chat.updatedAt >= g.from)!.chats.push(chat);
  }
  return groups.filter((g) => g.chats.length > 0);
}
