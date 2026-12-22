import { useState, type FormEvent } from "react";

import type { Clarify } from "../types";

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
}: {
  clarify: Clarify;
  onChoose: (request: string) => void;
  disabled: boolean;
  isLatest: boolean;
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
    <div className="clarify">
      <p className="clarify-question">{clarify.question}</p>
      <div className="clarify-options" role="group" aria-label={clarify.question}>
        {clarify.options.map((option, i) => (
          <button
            key={option.label}
            type="button"
            className="clarify-option"
            onClick={() => onChoose(option.request)}
            disabled={disabled}
          >
            <span className="clarify-number">{i + 1}</span>
            {option.label}
          </button>
        ))}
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
              <button type="submit" disabled={disabled || !own.trim()}>
                Send
              </button>
            </form>
          ) : (
            <button
              type="button"
              className="clarify-option"
              onClick={() => setTyping(true)}
              disabled={disabled}
            >
              <span className="clarify-number">{clarify.options.length + 1}</span>
              Other (type your own answer)
            </button>
          ))}
      </div>
    </div>
  );
}
