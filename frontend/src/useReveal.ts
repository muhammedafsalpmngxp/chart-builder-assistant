import { createContext, useEffect, useState } from "react";

/** True while an answer is still being typed out, so a half-shown script cannot be copied. */
export const RevealingContext = createContext(false);

/** Answers already typed out once. Coming back to a chat must not play them again. */
const played = new Set<string>();

const MIN_MS = 300;
const MAX_MS = 1500;

/**
 * Types a finished answer out instead of dropping it in all at once.
 *
 * The backend sends the script whole, so this is only presentation: it is short, it is skipped for
 * people who asked their system for less motion, and it always ends with the exact text.
 */
export function useReveal(id: string, text: string, fresh: boolean): { shown: string; done: boolean } {
  const animate =
    fresh &&
    text.length > 0 &&
    !played.has(id) &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [length, setLength] = useState(0);

  useEffect(() => {
    if (!animate) return;
    const total = Math.min(MAX_MS, Math.max(MIN_MS, text.length * 0.5));
    const start = performance.now();
    let frame = 0;
    const finish = () => {
      played.add(id);
      setLength(text.length);
    };
    const tick = (now: number) => {
      const progress = (now - start) / total;
      if (progress >= 1) return finish();
      setLength(Math.floor(text.length * progress));
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    // Frames stop in a background tab, and the answer must be complete there too.
    const fallback = setTimeout(finish, total + 250);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(fallback);
    };
  }, [animate, id, text]);

  const done = !animate || length >= text.length;
  return { shown: done ? text : text.slice(0, length), done };
}
