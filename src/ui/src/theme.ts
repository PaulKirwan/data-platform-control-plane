// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME
// @arch-rel: REL-CANVAS-THEME-01
//
// Theme module: docs/planning/alembic-design-system-specification.md §4.
// The stored theme is applied by the inline script in index.html before the
// stylesheets render; this module reads and changes it at runtime. There is no
// operating-system colour-scheme fallback: the default is optical-prism.

export type AlembicTheme = "optical-prism" | "mission-control" | "architectural-atelier";

export type Theme = AlembicTheme;

const STORAGE_KEY = "alembic-theme";

export { STORAGE_KEY };

export const DEFAULT_THEME: AlembicTheme = "optical-prism";

export const ALEMBIC_THEMES: ReadonlyArray<{
  id: AlembicTheme;
  label: string;
  description: string;
}> = [
  {
    id: "optical-prism",
    label: "Optical Prism",
    description: "Light, crisp architectural contrast",
  },
  {
    id: "mission-control",
    label: "Mission Control",
    description: "Dark, low-glare telemetry",
  },
  {
    id: "architectural-atelier",
    label: "Architectural Atelier",
    description: "Warm editorial briefing book",
  },
];

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

export function isTheme(value: unknown): value is AlembicTheme {
  return ALEMBIC_THEMES.some((theme) => theme.id === value);
}

/** The stored theme, or the default. Never consults the OS colour scheme. */
export function getTheme(): AlembicTheme {
  const stored = safeStorage()?.getItem(STORAGE_KEY) ?? null;
  return isTheme(stored) ? stored : DEFAULT_THEME;
}

/** Apply a theme to the document root and persist it. */
export function setTheme(theme: AlembicTheme): void {
  if (typeof document !== "undefined") {
    document.documentElement.setAttribute("data-theme", theme);
  }
  try {
    safeStorage()?.setItem(STORAGE_KEY, theme);
  } catch {
    // Storage can be unavailable (private mode, disabled storage); the theme
    // still applies for the session.
  }
}
