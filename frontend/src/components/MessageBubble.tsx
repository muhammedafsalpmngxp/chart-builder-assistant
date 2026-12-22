import { memo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { Message } from "../types";
import { RevealingContext, useReveal } from "../useReveal";
import { Chart } from "./Chart";
import { ClarifyChoices } from "./ClarifyChoices";
import { Code, CodeBlock } from "./CodeBlock";
import { ExportMenu } from "./ExportMenu";
import { RetryIcon } from "./Icons";
import { SqlDrawer } from "./SqlDrawer";

// Module-level, so the object is the same on every render and the code block keeps its state.
const MARKDOWN_COMPONENTS = { pre: CodeBlock, code: Code };

interface Props {
  message: Message;
  /** The question this answer came from — names the exported file and is what "Try again" sends. */
  question?: string;
  /** The user's next message, if there is one. */
  reply?: string;
  /** Sends the user's answer to the assistant's question, or a question again. */
  onSend: (request: string) => void;
  /** A turn is running, so nothing can be sent yet. */
  busy: boolean;
  /** This is the newest message in the transcript. */
  isLatest: boolean;
}

/** Memoised: progress ticks update one message, and a long chat holds many scripts. */
export const MessageBubble = memo(function MessageBubble({
  message,
  question,
  reply,
  onSend,
  busy,
  isLatest,
}: Props) {
  const { id, role, text, clarify, chart, sql, latency, pending, seconds, error, stopped, verified, exportToken } =
    message;
  const { shown, done } = useReveal(id, text, !!message.fresh && !clarify);

  if (role === "user") {
    return (
      <div className="user-row">
        <div className="user-text">{text}</div>
      </div>
    );
  }

  if (pending) {
    return (
      <div className="thinking" role="status">
        <span className="thinking-dot" aria-hidden="true" />
        {/* Keyed by the stage, so each new one fades in instead of jumping. */}
        <span key={pending} className="shimmer">
          {pending}
        </span>
        {!!seconds && <span className="thinking-time">{seconds}s</span>}
      </div>
    );
  }

  // The answer already IS the script, so list only queries it does not contain.
  const otherSql = (sql ?? []).filter((statement) => !text.includes(statement.trim()));

  return (
    <div className={`answer${error && !stopped ? " answer-error" : ""}${stopped ? " answer-stopped" : ""}`}>
      {verified === false && (
        <div className="unverified" role="status">
          ⚠ These figures could not be fully verified — treat them as indicative.
        </div>
      )}
      {clarify ? (
        <ClarifyChoices
          clarify={clarify}
          onChoose={onSend}
          disabled={busy}
          isLatest={isLatest}
          reply={reply}
        />
      ) : (
        <RevealingContext.Provider value={!done}>
          <div className={`markdown${done ? "" : " revealing"}`}>
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
              {shown}
            </ReactMarkdown>
          </div>
        </RevealingContext.Provider>
      )}
      {chart && <Chart spec={chart} />}
      {done && !clarify && (
        <div className="answer-tools">
          {/* Token presence alone gates this: it is null on any turn that retrieved nothing. */}
          {!error && exportToken && (
            <ExportMenu
              token={exportToken}
              question={question ?? ""}
              answer={text}
              verified={verified !== false}
            />
          )}
          {question && (
            <button
              className="tool-button"
              onClick={() => onSend(question)}
              disabled={busy}
              title="Ask this again"
            >
              <RetryIcon />
              Try again
            </button>
          )}
          {latency !== undefined && <span className="latency">{latency.toFixed(1)}s</span>}
        </div>
      )}
      {done && otherSql.length > 0 && <SqlDrawer statements={otherSql} />}
    </div>
  );
});
