// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME
// @arch-rel: REL-CANVAS-THEME-01
import { fireEvent, render, screen } from "@testing-library/react";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, relative, resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ThemeSwitcher } from "../src/components/ThemeSwitcher";
import { ALEMBIC_THEMES, DEFAULT_THEME, STORAGE_KEY, getTheme, setTheme } from "../src/theme";
import type { AlembicTheme } from "../src/theme";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "../src");
const indexHtml = readFileSync(resolve(here, "../index.html"), "utf8");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((entry) => {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) {
      return sourceFiles(path);
    }
    return /\.(css|ts|tsx)$/.test(entry) ? [path] : [];
  });
}

const BASE_TOKENS = [
  "--font-sans",
  "--font-mono",
  "--font-insight",
  "--radius-sm",
  "--radius-md",
  "--radius-lg",
  "--radius-pill",
  "--space-1",
  "--space-2",
  "--space-3",
  "--space-4",
  "--space-6",
  "--space-8",
  "--border-width",
  "--row-height-compact",
  "--row-height-default",
  "--theme-transition",
];

const THEME_TOKENS = [
  "--bg-canvas",
  "--bg-surface",
  "--bg-surface-subtle",
  "--bg-surface-elevated",
  "--border-default",
  "--border-strong",
  "--text-primary",
  "--text-secondary",
  "--text-muted",
  "--dikw-data",
  "--dikw-data-bg",
  "--dikw-info",
  "--dikw-info-bg",
  "--dikw-insight",
  "--dikw-insight-bg",
  "--dikw-action",
  "--dikw-action-hover",
  "--dikw-action-bg",
  "--dikw-action-fg",
  "--status-ok",
  "--status-warn",
  "--status-error",
  "--shadow-card",
  "--grid-dot-color",
];

const RETIRED_TOKENS = [
  "--bg-surface-muted",
  "--border-subtle",
  "--text-inverse",
  "--font-heading",
  "--canvas-grid-color",
  "--status-healthy",
  "--status-warning",
  "--status-healthy-bg",
  "--status-warning-bg",
  "--status-error-bg",
];

function themeBlock(css: string, theme: AlembicTheme): string {
  const start = css.search(new RegExp(`\\[data-theme=['"]${theme}['"]\\]`));
  expect(start, `selector for ${theme}`).toBeGreaterThanOrEqual(0);
  return css.slice(start, css.indexOf("}", start));
}

describe("theme module (specification §4)", () => {
  it("lists the three themes with labels and descriptions", () => {
    expect(ALEMBIC_THEMES.map((theme) => theme.id)).toEqual([
      "optical-prism",
      "mission-control",
      "architectural-atelier",
    ]);
    for (const theme of ALEMBIC_THEMES) {
      expect(theme.label.length).toBeGreaterThan(0);
      expect(theme.description.length).toBeGreaterThan(0);
    }
    expect(DEFAULT_THEME).toBe("optical-prism");
    expect(STORAGE_KEY).toBe("alembic-theme");
  });

  it("restores a stored theme and defaults to optical-prism otherwise", () => {
    window.localStorage.setItem(STORAGE_KEY, "mission-control");
    expect(getTheme()).toBe("mission-control");
    window.localStorage.setItem(STORAGE_KEY, "solarized");
    expect(getTheme()).toBe("optical-prism");
    window.localStorage.clear();
    expect(getTheme()).toBe("optical-prism");
  });

  it("never falls back to the operating-system colour scheme", () => {
    const matchMedia = vi.fn(() => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
    vi.stubGlobal("matchMedia", matchMedia);
    window.localStorage.clear();
    expect(getTheme()).toBe("optical-prism");
    expect(matchMedia).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("applies and persists the selected theme", () => {
    setTheme("architectural-atelier");
    expect(document.documentElement.dataset.theme).toBe("architectural-atelier");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("architectural-atelier");
    setTheme(DEFAULT_THEME);
  });
});

describe("ThemeSwitcher", () => {
  beforeEach(() => {
    window.localStorage.clear();
    setTheme(DEFAULT_THEME);
  });

  afterEach(() => {
    window.localStorage.clear();
  });

  it("renders the three themes and marks the current one", () => {
    render(<ThemeSwitcher />);
    expect(screen.getByRole("group", { name: /theme/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /optical prism/i })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /mission control/i })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: /architectural atelier/i })).toBeInTheDocument();
  });

  it("switches, applies and persists the selected theme", () => {
    render(<ThemeSwitcher />);
    fireEvent.click(screen.getByRole("button", { name: /mission control/i }));
    expect(document.documentElement.dataset.theme).toBe("mission-control");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("mission-control");
    expect(screen.getByRole("button", { name: /mission control/i })).toHaveAttribute("aria-pressed", "true");
  });

  it("restores the persisted theme on mount", () => {
    window.localStorage.setItem(STORAGE_KEY, "architectural-atelier");
    render(<ThemeSwitcher />);
    expect(document.documentElement.dataset.theme).toBe("architectural-atelier");
    expect(screen.getByRole("button", { name: /architectural atelier/i })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("design tokens (specification §2)", () => {
  const css = readFileSync(join(src, "styles/themes.css"), "utf8");

  it("defines the shared base tokens on :root", () => {
    const rootBlock = css.slice(css.indexOf(":root"), css.indexOf("}", css.indexOf(":root")));
    for (const token of BASE_TOKENS) {
      expect(rootBlock, token).toContain(`${token}:`);
    }
  });

  it("defines every theme token under each theme", () => {
    for (const { id } of ALEMBIC_THEMES) {
      const block = themeBlock(css, id);
      for (const token of THEME_TOKENS) {
        expect(block, `${id} ${token}`).toContain(`${token}:`);
      }
      expect(block, `${id} color-scheme`).toContain("color-scheme:");
    }
  });

  it("no longer defines the retired token names", () => {
    for (const token of RETIRED_TOKENS) {
      expect(css, token).not.toContain(`${token}:`);
    }
  });
});

describe("component styles (specification §2, §3, §5)", () => {
  const css = readFileSync(join(src, "styles.css"), "utf8");

  it("keeps every colour literal inside themes.css", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(src)) {
      if (relative(src, file) === join("styles", "themes.css")) {
        continue;
      }
      readFileSync(file, "utf8")
        .split("\n")
        .forEach((line, index) => {
          if (/#[0-9a-fA-F]{3,8}\b/.test(line) || /\b(rgba?|hsla?)\(/.test(line)) {
            offenders.push(`${relative(src, file)}:${index + 1}`);
          }
        });
    }
    expect(offenders).toEqual([]);
  });

  it("derives status backgrounds from the status tokens", () => {
    for (const token of ["--status-ok", "--status-warn", "--status-error"]) {
      expect(css).toContain(`color-mix(in srgb, var(${token})`);
    }
    for (const retired of ["--status-healthy-bg", "--status-warning-bg", "--status-error-bg"]) {
      expect(css).not.toContain(retired);
    }
  });

  it("uses the spacing scale", () => {
    expect(css).toContain("var(--space-4)");
    expect(css).toContain("var(--space-2)");
  });

  it("applies tabular numerals to metrics, data tables and code", () => {
    const rule = css.slice(css.indexOf(".metric"), css.indexOf("}", css.indexOf(".metric")));
    expect(rule).toContain(".data-table td");
    expect(rule).toContain("font-variant-numeric: tabular-nums");
  });

  it("uses the dot-grid canvas", () => {
    expect(css).toContain(".canvas-dot-grid");
    expect(css).toContain("var(--grid-dot-color)");
    expect(css).not.toContain("--canvas-grid-color");
  });

  it("maps the React Flow canvas variables to Alembic tokens", () => {
    expect(css).toContain("--xy-background-color");
  });

  it("reserves the insight face for insight text", () => {
    const insightRule = css.slice(css.indexOf(".cp-insight"), css.indexOf("}", css.indexOf(".cp-insight")));
    expect(insightRule).toContain("var(--font-insight)");
    const headingRule = css.slice(css.indexOf("h1,"), css.indexOf("}", css.indexOf("h1,")));
    expect(headingRule).toContain("var(--font-sans)");
    expect(headingRule).not.toContain("var(--font-insight)");
  });
});

describe("zero-flash initialisation (specification §1)", () => {
  it("applies the stored theme in an inline script before the app module", () => {
    const script = indexHtml.indexOf("alembic-theme");
    const moduleScript = indexHtml.indexOf('type="module"');
    expect(script).toBeGreaterThan(-1);
    expect(moduleScript).toBeGreaterThan(script);
    const inline = indexHtml.slice(indexHtml.lastIndexOf("<script", script), indexHtml.indexOf("</script>", script));
    expect(inline).toContain("localStorage.getItem('alembic-theme')");
    expect(inline).toContain("setAttribute('data-theme'");
    for (const { id } of ALEMBIC_THEMES) {
      expect(inline).toContain(id);
    }
  });
});
