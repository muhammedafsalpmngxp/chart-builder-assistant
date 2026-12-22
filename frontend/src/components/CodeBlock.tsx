import { useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { highlightSql } from "../highlightSql";
import { forSsms } from "../ssms";
import { RevealingContext } from "../useReveal";
import { CheckIcon, CopyIcon } from "./Icons";

/**
 * Put text on the clipboard. Resolves to false when the browser refuses.
 *
 * navigator.clipboard exists only on https:// and localhost. Opened over plain http from another
 * machine (http://<server>:5173) it is undefined, so fall back to the older copy command.
 */
async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Permission refused: try the fallback below.
  }
  const box = document.createElement("textarea");
  box.value = text;
  box.style.position = "fixed";
  box.style.opacity = "0";
  document.body.appendChild(box);
  box.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    box.remove();
  }
}

const LABELS = { idle: "Copy SQL", copied: "Copied", failed: "Copy failed" };

/** `code` in an answer: SQL gets colours, everything else is left as it is. */
export function Code({ className, children }: { className?: string; children?: ReactNode }) {
  return className === "language-sql" ? (
    <code>{highlightSql(String(children ?? ""))}</code>
  ) : (
    <code className={className}>{children}</code>
  );
}

/**
 * A fenced code block in an answer, with a button that copies it whole. Every answer is one T-SQL
 * script meant to be pasted into SSMS, so the copy is the script shown plus the lines that let it
 * run in a window that was already used (see forSsms).
 */
export function CodeBlock({ children }: { children?: ReactNode }) {
  const pre = useRef<HTMLPreElement>(null);
  const revealing = useContext(RevealingContext);
  const [state, setState] = useState<keyof typeof LABELS>("idle");

  // Back to "Copy SQL" after a moment; also cancels the timer if the message goes away.
  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(timer);
  }, [state]);

  const onCopy = async () => {
    const text = pre.current?.textContent?.trimEnd() ?? "";
    setState((await copyText(forSsms(text))) ? "copied" : "failed");
  };

  return (
    <div className="code-block">
      <div className="code-bar">
        <span>SQL</span>
        <button
          type="button"
          className={`copy-button${state === "idle" ? "" : ` copy-${state}`}`}
          onClick={onCopy}
          disabled={revealing}
          aria-live="polite"
        >
          <span key={state} className="pop">
            {state === "copied" ? <CheckIcon /> : <CopyIcon />}
          </span>
          {LABELS[state]}
        </button>
      </div>
      <pre ref={pre} className="sql-block">
        {children}
      </pre>
    </div>
  );
}
