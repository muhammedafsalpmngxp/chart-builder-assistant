import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Message } from "../types";
import { Chart } from "./Chart";
import { ClarifyChoices } from "./ClarifyChoices";
import { CodeBlock } from "./CodeBlock";
import { ExportMenu } from "./ExportMenu";
import { SqlDrawer } from "./SqlDrawer";

// Module-level, so the object is the same on every render and the code block keeps its state.
const MARKDOWN_COMPONENTS = { pre: CodeBlock };

interface Props {
  message: Message;
  /** The question this answer came from — names the exported file. */
  question?: string;
  /** Sends the user's answer to the assistant's question: a picked option or their own words. */
  onChoose: (request: string) => void;
  /** A turn is running, so a choice cannot be sent yet. */
  busy: boolean;
  /** This is the newest message in the transcript. */
  isLatest: boolean;
}

export function MessageBubble({ message, question, onChoose, busy, isLatest }: Props) {
  const { role, text, clarify, chart, sql, latency, pending, error, verified, exportToken } = message;

  if (role === "user") {
    return (
      <div className="row row-user">
        <div className="bubble bubble-user">{text}</div>
      </div>
    );
  }

  return (
    <div className="row row-assistant">
      <div className={`bubble bubble-assistant${error ? " bubble-error" : ""}`}>
        {pending ? (
          <div className="pending">
            <span className="dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span>{pending}</span>
          </div>
        ) : (
          <>
            {verified === false && (
              <div className="unverified" role="status">
                ⚠ These figures could not be fully verified — treat them as indicative.
              </div>
            )}
            {clarify ? (
              <ClarifyChoices
                clarify={clarify}
                onChoose={onChoose}
                disabled={busy}
                isLatest={isLatest}
              />
            ) : (
              <div className="markdown">
                <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
                  {text}
                </ReactMarkdown>
              </div>
            )}
            {chart && <Chart spec={chart} />}
            <div className="answer-tools">
              {sql && sql.length > 0 && <SqlDrawer statements={sql} />}
              {/* Token presence alone gates this: it is null on chitchat/clarify and on any turn
                  that retrieved nothing, so no route check is needed. Independent of the SQL
                  drawer, which is off by default. */}
              {!error && exportToken && (
                <ExportMenu
                  token={exportToken}
                  question={question ?? ""}
                  answer={text}
                  verified={verified !== false}
                />
              )}
            </div>
            {latency !== undefined && (
              <div className="meta">{latency.toFixed(1)}s</div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
