// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME
import { useEffect, useState } from "react";

import { THEMES, THEME_LABELS, applyTheme, persistTheme, resolveInitialTheme } from "../theme";
import type { Theme } from "../theme";

export function ThemeSwitcher({ className }: { className?: string }) {
  const [theme, setTheme] = useState<Theme>(() => resolveInitialTheme());

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  function select(next: Theme) {
    setTheme(next);
    persistTheme(next);
    applyTheme(next);
  }

  return (
    <div
      className={className ? `cp-theme-switch ${className}` : "cp-theme-switch"}
      role="group"
      aria-label="Theme"
    >
      {THEMES.map((option) => (
        <button
          key={option}
          type="button"
          className={`cp-theme-option${option === theme ? " is-active" : ""}`}
          aria-pressed={option === theme}
          onClick={() => select(option)}
        >
          {THEME_LABELS[option]}
        </button>
      ))}
    </div>
  );
}
