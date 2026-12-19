// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME
import { fireEvent, render, screen } from "@testing-library/react";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, relative, resolve } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";

import { ThemeSwitcher } from "../src/components/ThemeSwitcher";
import {
  DEFAULT_THEME,
  STORAGE_KEY,
  THEMES,
  applyTheme,
  persistTheme,
  resolveInitialTheme,
} from "../src/theme";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "../src");

function memoryStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value);
    },
    values,
  };
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((entry) => {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) {
      return sourceFiles(path);
    }
    return /\.(css|ts|tsx)$/.test(entry) ? [path] : [];
  });
}

describe("theme module", () => {
  it("exposes the three specification themes with optical-prism as the default", () => {
    expect(THEMES).toEqual(["optical-prism", "mission-control", "architectural-atelier"]);
    expect(DEFAULT_THEME).toBe("optical-prism");
    expect(STORAGE_KEY).toBe("alembic-theme");
  });

  it("restores a stored theme", () => {
    const storage = memoryStorage({ [STORAGE_KEY]: "mission-control" });
    expect(resolveInitialTheme({ storage, prefersDark: false })).toBe("mission-control");
  });

  it("falls back to mission-control on a dark first visit", () => {
    expect(resolveInitialTheme({ storage: memoryStorage(), prefersDark: true })).toBe(
      "mission-control",
    );
  });

  it("falls back to optical-prism otherwise", () => {
    expect(resolveInitialTheme({ storage: memoryStorage(), prefersDark: false })).toBe(
      "optical-prism",
    );
    expect(resolveInitialTheme({ storage: null, prefersDark: false })).toBe("optical-prism");
  });

  it("ignores an unknown stored value", () => {
    const storage = memoryStorage({ [STORAGE_KEY]: "solarized" });
    expect(resolveInitialTheme({ storage, prefersDark: false })).toBe("optical-prism");
  });

  it("applies the theme to the document root", () => {
    applyTheme("architectural-atelier");
    expect(document.documentElement.dataset.theme).toBe("architectural-atelier");
    applyTheme(DEFAULT_THEME);
  });

  it("persists under alembic-theme", () => {
    const storage = memoryStorage();
    persistTheme("mission-control", storage);
    expect(storage.values.get(STORAGE_KEY)).toBe("mission-control");
  });
});

describe("ThemeSwitcher", () => {
  beforeEach(() => {
    window.localStorage.clear();
    applyTheme(DEFAULT_THEME);
  });

  it("renders the three themes and marks the current one", () => {
    render(<ThemeSwitcher />);
    const group = screen.getByRole("group", { name: /theme/i });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /optical prism/i })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: /mission control/i })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(screen.getByRole("button", { name: /architectural atelier/i })).toBeInTheDocument();
  });

  it("switches, applies and persists the selected theme", () => {
    render(<ThemeSwitcher />);
    fireEvent.click(screen.getByRole("button", { name: /mission control/i }));
    expect(document.documentElement.dataset.theme).toBe("mission-control");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("mission-control");
    expect(screen.getByRole("button", { name: /mission control/i })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("restores the persisted theme on mount", () => {
    window.localStorage.setItem(STORAGE_KEY, "architectural-atelier");
    render(<ThemeSwitcher />);
    expect(document.documentElement.dataset.theme).toBe("architectural-atelier");
    expect(screen.getByRole("button", { name: /architectural atelier/i })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});

describe("design tokens", () => {
  const requiredTokens = [
    "--bg-canvas",
    "--bg-surface",
    "--bg-surface-elevated",
    "--bg-surface-muted",
    "--border-subtle",
    "--border-strong",
    "--text-primary",
    "--text-secondary",
    "--text-muted",
    "--text-inverse",
    "--dikw-data",
    "--dikw-data-bg",
    "--dikw-info",
    "--dikw-info-bg",
    "--dikw-insight",
    "--dikw-insight-bg",
    "--dikw-action",
    "--dikw-action-hover",
    "--dikw-action-bg",
    "--status-healthy",
    "--status-healthy-bg",
    "--status-warning",
    "--status-warning-bg",
    "--status-error",
    "--status-error-bg",
    "--font-sans",
    "--font-heading",
    "--font-mono",
    "--radius-sm",
    "--radius-md",
    "--radius-lg",
    "--shadow-card",
    "--border-width",
    "--canvas-grid-color",
  ];

  it("themes.css defines every specification token under each theme", () => {
    const css = readFileSync(join(src, "styles/themes.css"), "utf8");
    for (const theme of THEMES) {
      const start = css.indexOf(`[data-theme="${theme}"]`);
      expect(start, `selector for ${theme}`).toBeGreaterThanOrEqual(0);
      const end = css.indexOf("}", start);
      const block = css.slice(start, end);
      for (const token of requiredTokens) {
        expect(block, `${theme} ${token}`).toContain(`${token}:`);
      }
      expect(block, `${theme} color-scheme`).toContain("color-scheme:");
    }
    expect(css).toContain('[data-theme="optical-prism"]');
    expect(css).toContain(":root");
  });

  it("keeps every colour literal inside themes.css", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(src)) {
      if (relative(src, file) === join("styles", "themes.css")) {
        continue;
      }
      const text = readFileSync(file, "utf8");
      const lines = text.split("\n");
      lines.forEach((line, index) => {
        if (/#[0-9a-fA-F]{3,8}\b/.test(line) || /\b(rgba?|hsla?)\(/.test(line)) {
          offenders.push(`${relative(src, file)}:${index + 1}`);
        }
      });
    }
    expect(offenders).toEqual([]);
  });

  it("uses tabular numerals for numeric content", () => {
    const css = readFileSync(join(src, "styles.css"), "utf8");
    expect(css).toContain("font-variant-numeric: tabular-nums");
  });

  it("maps the React Flow canvas variables to Alembic tokens", () => {
    const css = readFileSync(join(src, "styles.css"), "utf8");
    expect(css).toContain("--xy-background-color");
    expect(css).toContain("--canvas-grid-color");
  });
});
