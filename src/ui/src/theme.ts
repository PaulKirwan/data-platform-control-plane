// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME
// @arch-rel: REL-CANVAS-THEME-01
export const THEMES = ["optical-prism", "mission-control", "architectural-atelier"] as const;

export type Theme = (typeof THEMES)[number];

export const DEFAULT_THEME: Theme = "optical-prism";
export const DARK_THEME: Theme = "mission-control";
export const STORAGE_KEY = "alembic-theme";

export const THEME_LABELS: Record<Theme, string> = {
  "optical-prism": "Optical Prism",
  "mission-control": "Mission Control",
  "architectural-atelier": "Architectural Atelier",
};

export interface ThemeEnvironment {
  storage?: Pick<Storage, "getItem" | "setItem"> | null;
  prefersDark?: boolean;
}

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

function prefersDarkScheme(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  );
}

export function isTheme(value: unknown): value is Theme {
  return typeof value === "string" && (THEMES as readonly string[]).includes(value);
}

export function resolveInitialTheme(env: ThemeEnvironment = {}): Theme {
  const storage = env.storage === undefined ? safeStorage() : env.storage;
  const stored = storage?.getItem(STORAGE_KEY) ?? null;
  if (isTheme(stored)) {
    return stored;
  }
  const prefersDark = env.prefersDark === undefined ? prefersDarkScheme() : env.prefersDark;
  return prefersDark ? DARK_THEME : DEFAULT_THEME;
}

export function applyTheme(
  theme: Theme,
  root: HTMLElement | null = typeof document === "undefined" ? null : document.documentElement,
): void {
  if (root) {
    root.dataset.theme = theme;
  }
}

export function persistTheme(
  theme: Theme,
  storage: Pick<Storage, "setItem"> | null = safeStorage(),
): void {
  try {
    storage?.setItem(STORAGE_KEY, theme);
  } catch {
    // Storage can be unavailable (private mode, disabled storage); the theme
    // still applies for the session.
  }
}

export function initTheme(env: ThemeEnvironment = {}): Theme {
  const theme = resolveInitialTheme(env);
  applyTheme(theme);
  return theme;
}
