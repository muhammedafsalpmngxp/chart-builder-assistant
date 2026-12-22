import { useEffect, useState } from "react";

import { groupByDay, type Chat } from "../chats";
import type { InfoResponse } from "../types";
import { LogoIcon, NewChatIcon, SidebarIcon, TrashIcon } from "./Icons";

interface Props {
  open: boolean;
  onClose: () => void;
  chats: Chat[];
  activeId: string;
  /** Chats with an answer still on its way. */
  running: ReadonlySet<string>;
  onNew: () => void;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  info: InfoResponse | null;
}

export function Sidebar({
  open,
  onClose,
  chats,
  activeId,
  running,
  onNew,
  onOpen,
  onDelete,
  info,
}: Props) {
  // Deleting cannot be undone, so the first click only asks.
  const [confirming, setConfirming] = useState<string | null>(null);
  useEffect(() => {
    if (!confirming) return;
    const timer = setTimeout(() => setConfirming(null), 4000);
    return () => clearTimeout(timer);
  }, [confirming]);

  return (
    <>
      <div className="backdrop" onClick={onClose} aria-hidden="true" />
      {/* inert: a closed sidebar must not be reachable with the keyboard. */}
      <aside className="sidebar" aria-label="Chats" {...(open ? {} : { inert: "" })}>
        <div className="sidebar-inner">
          <div className="sidebar-head">
            <span className="brand">
              <LogoIcon />
              Al-Tasnim
            </span>
            <button className="icon-button" onClick={onClose} title="Close sidebar" aria-label="Close sidebar">
              <SidebarIcon />
            </button>
          </div>

          <button className="new-chat" onClick={onNew}>
            <NewChatIcon />
            New chat
          </button>

          <nav className="chat-list" aria-label="Past chats">
            {groupByDay(chats).map((group) => (
              <section key={group.label}>
                <h2>{group.label}</h2>
                {group.chats.map((chat) => (
                  <div key={chat.id} className={`chat-item${chat.id === activeId ? " chat-active" : ""}`}>
                    <button
                      className="chat-open"
                      onClick={() => onOpen(chat.id)}
                      title={chat.title}
                      aria-current={chat.id === activeId ? "page" : undefined}
                    >
                      {running.has(chat.id) && <span className="chat-running" title="Answering" />}
                      <span className="chat-title">{chat.title}</span>
                    </button>
                    {confirming === chat.id ? (
                      <button className="chat-confirm" autoFocus onClick={() => onDelete(chat.id)}>
                        Delete?
                      </button>
                    ) : (
                      <button
                        className="chat-delete"
                        onClick={() => setConfirming(chat.id)}
                        title="Delete chat"
                        aria-label={`Delete chat: ${chat.title}`}
                      >
                        <TrashIcon />
                      </button>
                    )}
                  </div>
                ))}
              </section>
            ))}
            {chats.length === 0 && <p className="chat-none">Your chats will appear here.</p>}
          </nav>

          <footer className="sidebar-foot">
            <span className={`status-dot${info ? " status-on" : ""}`} aria-hidden="true" />
            <span>{info ? `${info.database} · read-only` : "Connecting to the backend…"}</span>
            {info && <small>{info.model}</small>}
          </footer>
        </div>
      </aside>
    </>
  );
}
