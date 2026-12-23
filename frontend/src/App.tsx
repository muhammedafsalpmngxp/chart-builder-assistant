import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { fetchInfo, streamChat } from "./api/client";
import { loadChats, newId, saveChats, type Chat } from "./chats";
import { Composer } from "./components/Composer";
import { ArrowDownIcon, MoonIcon, NewChatIcon, SidebarIcon, SunIcon } from "./components/Icons";
import { MessageBubble } from "./components/MessageBubble";
import { Sidebar } from "./components/Sidebar";
import { SUGGESTIONS } from "./suggestions";
import { useTheme } from "./theme";
import type { InfoResponse, Message, Turn } from "./types";
import { useSpeaker } from "./voice/useSpeaker";
import { useVoiceRecorder } from "./voice/useVoiceRecorder";

const isNarrow = () => window.matchMedia("(max-width: 820px)").matches;

/** The API is stateless — the client owns the conversation and replays it every turn. */
function historyFrom(list: Message[]): Turn[] {
  const turns: Turn[] = [];
  for (let i = 0; i < list.length - 1; i++) {
    if (list[i].role === "user" && list[i + 1].role === "assistant" && !list[i + 1].error) {
      turns.push({ user: list[i].text, assistant: list[i + 1].text });
    }
  }
  return turns;
}

/** A question together with its answer: the unit that is scrolled to and laid out. */
function turnsOf(list: Message[]): Message[][] {
  const turns: Message[][] = [];
  for (const message of list) {
    if (message.role === "user" || turns.length === 0) turns.push([message]);
    else turns[turns.length - 1].push(message);
  }
  return turns;
}

export default function App() {
  const [chats, setChats] = useState<Chat[]>(loadChats);
  // Not in `chats` until its first message, so an unused new chat never shows up in the list.
  const [activeId, setActiveId] = useState(newId);
  const [running, setRunning] = useState<ReadonlySet<string>>(new Set());
  const [info, setInfo] = useState<InfoResponse | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(() => !isNarrow());
  const [atEnd, setAtEnd] = useState(true);
  const [theme, toggleTheme] = useTheme();

  const aborts = useRef(new Map<string, AbortController>());
  const deleted = useRef(new Set<string>());
  const scroller = useRef<HTMLDivElement>(null);

  const messages = chats.find((c) => c.id === activeId)?.messages ?? [];
  const busy = running.has(activeId);
  const empty = messages.length === 0;

  // Voice (optional). Both hooks are inert unless the backend reports voice as available: the
  // recorder only runs when the mic is pressed, and the speaker only when a spoken question was
  // asked. Neither is on the typed-question path.
  const speaker = useSpeaker();
  // speakReply=true here is what makes a spoken question get a spoken answer.
  const recorder = useVoiceRecorder((text) => void send(text, true));

  // Keep trying: the page is often opened before the backend has finished starting.
  useEffect(() => {
    if (info) return;
    let timer: number;
    const ask = () =>
      fetchInfo()
        .then(setInfo)
        .catch(() => {
          timer = window.setTimeout(ask, 5000);
        });
    void ask();
    return () => window.clearTimeout(timer);
  }, [info]);

  // Progress ticks arrive every couple of seconds; saving waits for them to settle.
  useEffect(() => {
    const timer = window.setTimeout(() => saveChats(chats, deleted.current), 400);
    return () => window.clearTimeout(timer);
  }, [chats]);

  const measure = useCallback(() => {
    const el = scroller.current;
    if (el) setAtEnd(el.scrollHeight - el.scrollTop - el.clientHeight < 120);
  }, []);

  /** Bring the newest question to the top of the screen, so its answer grows below it. */
  const showLastTurn = useCallback((behavior: ScrollBehavior) => {
    const el = scroller.current;
    const last = el?.querySelector<HTMLElement>(".turn:last-of-type");
    if (el && last) el.scrollTo({ top: last.offsetTop - 12, behavior });
  }, []);

  const lastUserId = [...messages].reverse().find((m) => m.role === "user")?.id;
  const seen = useRef({ chat: activeId, message: lastUserId });
  useLayoutEffect(() => {
    // Opening another chat jumps there; a new question glides up.
    const switched = seen.current.chat !== activeId;
    seen.current = { chat: activeId, message: lastUserId };
    if (lastUserId) showLastTurn(switched ? "auto" : "smooth");
    measure();
  }, [activeId, lastUserId, showLastTurn, measure]);

  // The conversation also grows without scrolling, while an answer is being typed out.
  useEffect(() => {
    const thread = scroller.current?.querySelector(".thread");
    if (!thread) return;
    const observer = new ResizeObserver(measure);
    observer.observe(thread);
    return () => observer.disconnect();
  }, [activeId, empty, measure]);

  function updateMessages(chatId: string, change: (list: Message[]) => Message[]) {
    setChats((prev) =>
      prev.map((c) => (c.id === chatId ? { ...c, messages: change(c.messages) } : c)),
    );
  }

  function setRunningFor(chatId: string, on: boolean) {
    setRunning((prev) => {
      const next = new Set(prev);
      if (on) next.add(chatId);
      else next.delete(chatId);
      return next;
    });
  }

  /**
   * `speakReply` is true ONLY when the question arrived by voice, so a typed question stays
   * silent. The pipeline itself is identical either way — voice only supplies the text and
   * optionally reads the finished answer back.
   *
   * The chat is fixed when sending starts: the user may open another one while this runs, and the
   * answer still belongs here.
   */
  async function send(question: string, speakReply = false) {
    const chatId = activeId;
    if (aborts.current.has(chatId)) return;
    const stamp = newId();
    const userMsg: Message = { id: `u${stamp}`, role: "user", text: question };
    const replyId = `a${stamp}`;
    const reply: Message = { id: replyId, role: "assistant", text: "", pending: "Thinking" };

    // Turns the server already has in its memory of this chat are not sent again. A memory that claims
    // more turns than the chat has cannot belong to it: send everything and let the server start over.
    const allTurns = historyFrom(messages);
    const kept = chats.find((c) => c.id === chatId)?.memory;
    const memory = kept && kept.turns <= allTurns.length ? kept : undefined;
    const history = allTurns.slice(memory?.turns ?? 0);
    const now = Date.now();
    setChats((prev) => {
      const chat = prev.find((c) => c.id === chatId) ?? {
        id: chatId,
        title: question.slice(0, 80),
        updatedAt: now,
        messages: [],
      };
      return [
        { ...chat, updatedAt: now, messages: [...chat.messages, userMsg, reply] },
        ...prev.filter((c) => c.id !== chatId),
      ];
    });
    const controller = new AbortController();
    aborts.current.set(chatId, controller);
    setRunningFor(chatId, true);

    const patch = (changes: Partial<Message> | ((m: Message) => Partial<Message>)) =>
      updateMessages(chatId, (list) =>
        list.map((m) =>
          m.id === replyId
            ? { ...m, ...(typeof changes === "function" ? changes(m) : changes) }
            : m,
        ),
      );
    const fail = (text: string) => patch({ text, error: true, pending: undefined });

    await streamChat(
      { question, history, memory, include_sql: true },
      {
        // The backend reports the real step it just finished. A heartbeat carries no stage, so
        // the last real one is kept and only the elapsed time ticks up.
        onStatus: (stage, seconds) =>
          patch((m) => (m.pending ? { pending: stage ?? m.pending, seconds: seconds || m.seconds } : {})),
        onSql: (sql) => patch((m) => ({ sql: [...(m.sql ?? []), sql] })),
        onChart: (chart) => patch({ chart }),
        onDone: (payload) => {
          patch({
            text: payload.answer || "(no answer produced)",
            route: payload.route,
            clarify: payload.clarify ?? undefined,
            verified: payload.verified ?? true,
            latency: payload.latency_seconds,
            chart: payload.chart ?? undefined,
            // Null on a clarifying question, which is precisely when there is nothing to export.
            exportToken: payload.export_token ?? null,
            pending: undefined,
            fresh: true,
          });
          setChats((prev) =>
            prev.map((c) => (c.id === chatId ? { ...c, memory: payload.memory ?? undefined } : c)),
          );
          // Read the answer back only for a spoken question. speak() is fire-and-forget and
          // swallows its own errors, so a TTS problem can never affect the answer on screen.
          if (speakReply && payload.answer) void speaker.speak(payload.answer);
        },
        onError: fail,
      },
      controller.signal,
    );

    // The stream can also just end, with neither an answer nor an error.
    if (!controller.signal.aborted) {
      patch((m) =>
        m.pending
          ? { text: "The connection closed before an answer arrived.", error: true, pending: undefined }
          : {},
      );
    }
    // After Stop, a newer question may already be running in this chat.
    if (aborts.current.get(chatId) === controller) {
      aborts.current.delete(chatId);
      setRunningFor(chatId, false);
    }
  }

  function stop(chatId = activeId) {
    aborts.current.get(chatId)?.abort();
    aborts.current.delete(chatId);
    setRunningFor(chatId, false);
    updateMessages(chatId, (list) =>
      list.map((m) =>
        m.pending ? { ...m, pending: undefined, text: "Stopped.", error: true, stopped: true } : m,
      ),
    );
  }

  function openChat(id: string) {
    setActiveId(id);
    if (isNarrow()) setSidebarOpen(false);
  }

  const newChat = useCallback(() => {
    setActiveId((current) => (empty ? current : newId()));
    if (isNarrow()) setSidebarOpen(false);
  }, [empty]);

  function deleteChat(id: string) {
    if (aborts.current.has(id)) stop(id);
    deleted.current.add(id);
    setChats((prev) => prev.filter((c) => c.id !== id));
    if (id === activeId) setActiveId(newId());
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "o") {
        e.preventDefault();
        newChat();
      } else if (e.key === "Escape" && isNarrow()) {
        setSidebarOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [newChat]);

  // One stable function for the memoised messages; it always calls the newest `send`.
  const latestSend = useRef(send);
  latestSend.current = send;
  const sendAgain = useCallback((request: string) => void latestSend.current(request), []);

  const turns = turnsOf(messages);

  return (
    <div className="app" data-sidebar={sidebarOpen ? "open" : "closed"}>
      <Sidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        chats={chats}
        activeId={activeId}
        running={running}
        onNew={newChat}
        onOpen={openChat}
        onDelete={deleteChat}
        info={info}
      />

      <main className={`main${empty ? " main-empty" : ""}`}>
        <header className="topbar">
          {!sidebarOpen && (
            <>
              <button
                className="icon-button"
                onClick={() => setSidebarOpen(true)}
                title="Open sidebar"
                aria-label="Open sidebar"
              >
                <SidebarIcon />
              </button>
              <button
                className="icon-button"
                onClick={newChat}
                title="New chat (Ctrl+Shift+O)"
                aria-label="New chat"
              >
                <NewChatIcon />
              </button>
            </>
          )}
          <h1>Al-Tasnim AI Assistant</h1>
          <button
            className="icon-button topbar-end"
            onClick={toggleTheme}
            title={theme === "dark" ? "Light mode" : "Dark mode"}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          >
            <span key={theme} className="pop">
              {theme === "dark" ? <SunIcon /> : <MoonIcon />}
            </span>
          </button>
        </header>

        <div className="scroller" ref={scroller} onScroll={measure}>
          {empty ? (
            <h2 className="greeting">What chart do you need?</h2>
          ) : (
            <div key={activeId} className="thread">
              {turns.map((turn, t) => (
                <section key={turn[0].id} className="turn">
                  {turn.map((m) => (
                    <MessageBubble
                      key={m.id}
                      message={m}
                      question={m.role === "assistant" && turn[0].role === "user" ? turn[0].text : ""}
                      reply={turns[t + 1]?.[0].text}
                      onSend={sendAgain}
                      busy={busy}
                      isLatest={t === turns.length - 1}
                    />
                  ))}
                </section>
              ))}
            </div>
          )}
        </div>

        <div className="dock">
          <button
            className={`to-end${empty || atEnd ? "" : " to-end-on"}`}
            onClick={() =>
              scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" })
            }
            tabIndex={empty || atEnd ? -1 : 0}
            title="Go to the end"
            aria-label="Go to the end"
          >
            <ArrowDownIcon />
          </button>
          <Composer
            chatId={activeId}
            busy={busy}
            onSend={(question) => void send(question)}
            onStop={() => stop()}
            recorder={recorder}
            speaking={speaker.speaking}
            onStopSpeaking={speaker.stop}
          />
        </div>

        {/* Takes up the lower half while the chat is empty, which centres the message box. It shrinks
            to nothing with the first message, and that is what slides the box down. */}
        <div className="below" {...(empty ? {} : { inert: "" })}>
          <div className="suggestions">
            {SUGGESTIONS.map((s, i) => (
              <button
                key={s}
                className="chip"
                style={{ animationDelay: `${150 + i * 60}ms` }}
                onClick={() => void send(s)}
              >
                {s}
              </button>
            ))}
          </div>
        </div>

        <p className="disclaimer">Al-Tasnim AI Assistant can make mistakes. Check important info.</p>
      </main>
    </div>
  );
}
