import { useState, type FormEvent } from "react";

import type { Clarify } from "../types";
import { ArrowUpIcon, CheckIcon } from "./Icons";

/**
 * The assistant's question when a request has more than one meaning, with one button per answer.
 *
 * A button sends the option's `request`, which is a complete question, so the choice does not depend
 * on the earlier messages to be understood. "Other" is for an answer that is not listed: what is typed
 * is sent as it is, and the backend joins it with the original question. That only works as a reply to
 * the newest message, so `Other` is offered there alone.
 */
export function ClarifyChoices({
  clarify,
  onChoose,
  disabled,
  isLatest,
  reply,
}: {
  clarify: Clarify;
  onChoose: (request: string) => void;
  disabled: boolean;
  isLatest: boolean;
  /** What the user said next, to mark the option they picked. */
  reply?: string;
}) {
  const [typing, setTyping] = useState(false);
  const [own, setOwn] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const answer = own.trim();
    if (!answer || disabled) return;
    onChoose(answer);
    setTyping(false);
    setOwn("");
  }

  return (
    <div className={`clarify${isLatest ? "" : " clarify-past"}`}>
      <p className="clarify-question">{clarify.question}</p>
      <div className="clarify-options" role="group" aria-label={clarify.question}>
        {clarify.options.map((option, i) => {
          const picked = reply === option.request || reply === String(i + 1);
          return (
            <button
              key={option.label}
              type="button"
              className={`clarify-option${picked ? " clarify-picked" : ""}`}
              style={{ animationDelay: `${80 + i * 50}ms` }}
              onClick={() => onChoose(option.request)}
              disabled={disabled}
            >
              <span className="clarify-number">{picked ? <CheckIcon /> : i + 1}</span>
              <span className="clarify-label">{option.label}</span>
            </button>
          );
        })}
        {isLatest &&
          (typing ? (
            <form className="clarify-own" onSubmit={submit}>
              <input
                autoFocus
                value={own}
                onChange={(e) => setOwn(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setTyping(false)}
                placeholder="Type what you mean"
                aria-label="Your own answer"
                maxLength={500}
              />
              <button type="submit" disabled={disabled || !own.trim()} aria-label="Send">
                <ArrowUpIcon />
              </button>
            </form>
          ) : (
            <button
              type="button"
              className="clarify-option"
              style={{ animationDelay: `${80 + clarify.options.length * 50}ms` }}
              onClick={() => setTyping(true)}
              disabled={disabled}
            >
              <span className="clarify-number">{clarify.options.length + 1}</span>
              <span className="clarify-label">Other (type your own answer)</span>
            </button>
          ))}
      </div>
    </div>
  );
}
