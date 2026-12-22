import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { MicButton } from "../voice/MicButton";
import type { VoiceRecorder } from "../voice/useVoiceRecorder";
import { ArrowUpIcon } from "./Icons";

interface Props {
  /** The chat being typed in: switching chats puts the cursor back in the box. */
  chatId: string;
  busy: boolean;
  onSend: (question: string) => void;
  onStop: () => void;
  /** Voice controls. MicButton renders nothing when the backend has no voice. */
  recorder: VoiceRecorder;
  speaking: boolean;
  onStopSpeaking: () => void;
}

export function Composer({
  chatId,
  busy,
  onSend,
  onStop,
  recorder,
  speaking,
  onStopSpeaking,
}: Props) {
  const [value, setValue] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);

  // Not on touch screens, where focusing would open the keyboard over the page.
  useEffect(() => {
    if (window.matchMedia("(hover: hover)").matches) box.current?.focus();
  }, [chatId]);

  // Grow with the text up to the CSS max-height, then scroll.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);

  function submit() {
    const question = value.trim();
    if (!question || busy) return;
    onSend(question);
    setValue("");
    box.current?.focus();
  }

  return (
    // The whole card focuses the box, as its empty space looks like part of it.
    <div
      className="composer"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          e.preventDefault();
          box.current?.focus();
        }
      }}
    >
      <textarea
        ref={box}
        rows={1}
        value={value}
        placeholder="Describe the chart you need"
        aria-label="Describe the chart you need"
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          // isComposing: Enter that confirms an IME suggestion is not "send".
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
      />

      <div className="composer-bar">
        <MicButton
          recorder={recorder}
          speaking={speaking}
          onStopSpeaking={onStopSpeaking}
          busy={busy}
        />
        <button
          type="button"
          className={`send${busy ? " send-stop" : ""}`}
          onClick={busy ? onStop : submit}
          disabled={!busy && !value.trim()}
          title={busy ? "Stop" : "Send"}
          aria-label={busy ? "Stop" : "Send"}
        >
          <span className="send-arrow">
            <ArrowUpIcon />
          </span>
          <span className="send-square" />
        </button>
      </div>
    </div>
  );
}
