import { useEffect, useState } from "react";

export type Theme = "dark" | "light";

const KEY = "altasnim.theme";

function initial(): Theme {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    /* storage blocked: fall through to the system setting */
  }
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

// Set while the module loads, before the first paint, so the page never flashes in the other theme.
document.documentElement.dataset.theme = initial();

/** The colour theme: the system's until the user picks one, which is then remembered. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(initial);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* not remembered, still applied */
    }
  };
  return [theme, toggle];
}
