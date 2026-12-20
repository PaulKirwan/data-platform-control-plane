// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME
import { useEffect, useState } from "react";

import { ALEMBIC_THEMES, getTheme, setTheme } from "../theme";
import type { AlembicTheme } from "../theme";

export function ThemeSwitcher({ className }: { className?: string }) {
  const [theme, setCurrent] = useState<AlembicTheme>(() => getTheme());

  useEffect(() => {
    setTheme(theme);
  }, [theme]);

  function select(next: AlembicTheme) {
    setCurrent(next);
    setTheme(next);
  }

  return (
    <div
      className={className ? `cp-theme-switch ${className}` : "cp-theme-switch"}
      role="group"
      aria-label="Theme"
    >
      {ALEMBIC_THEMES.map((option) => (
        <button
          key={option.id}
          type="button"
          title={option.description}
          className={`cp-theme-option${option.id === theme ? " is-active" : ""}`}
          aria-pressed={option.id === theme}
          onClick={() => select(option.id)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
