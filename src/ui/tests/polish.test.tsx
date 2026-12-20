// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
// @arch-rel: REL-CANVAS-THEME-01
import { act, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ActionRail } from "../src/components/ActionRail";
import type { RailAction } from "../src/components/ActionRail";
import { AppShell } from "../src/components/AppShell";
import { CommandPalette } from "../src/components/CommandPalette";
import { Dialog } from "../src/components/Dialog";
import { NavRail } from "../src/components/NavRail";
import { Notice } from "../src/components/Notice";
import { SkeletonRows } from "../src/components/Skeleton";
import type { Insight } from "../src/model/insight";
import { SECTIONS } from "../src/model/sections";
import { ALEMBIC_THEMES } from "../src/theme";
import { CatalogView } from "../src/views/CatalogView";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "../src");
const themesCss = readFileSync(join(src, "styles/themes.css"), "utf8");
const stylesCss = readFileSync(join(src, "styles.css"), "utf8");

type Rgb = [number, number, number];

function parseColor(value: string): Rgb {
  const text = value.trim();
  if (text.startsWith("#")) {
    const hex = text.slice(1);
    return [0, 2, 4].map((index) => parseInt(hex.slice(index, index + 2), 16) / 255) as Rgb;
  }
  const parts = text.match(/[\d.]+/g)?.map(Number) ?? [0, 0, 0];
  return [parts[0] / 255, parts[1] / 255, parts[2] / 255];
}

function mix(a: Rgb, b: Rgb, share: number): Rgb {
  return [0, 1, 2].map((index) => a[index] * share + b[index] * (1 - share)) as Rgb;
}

function luminance([r, g, b]: Rgb): number {
  const channel = (value: number) =>
    value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function contrast(a: Rgb, b: Rgb): number {
  const first = luminance(a);
  const second = luminance(b);
  return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
}

function block(css: string, selector: string): string {
  const start = css.indexOf(selector);
  expect(start, selector).toBeGreaterThanOrEqual(0);
  return css.slice(start, css.indexOf("}", start));
}

function themeTokens(theme: string): Record<string, string> {
  const raw = block(themesCss, `[data-theme='${theme}']`);
  const tokens: Record<string, string> = {};
  for (const match of raw.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)) {
    tokens[match[1]] = match[2].trim();
  }
  return tokens;
}

/** Resolve a token that is either a colour or `color-mix(in srgb, var(--a) P%, var(--b))`. */
function resolveToken(name: string, tokens: Record<string, string>): Rgb {
  const value = tokens[name];
  expect(value, name).toBeTruthy();
  const mixMatch = value.match(/color-mix\(in srgb, var\((--[a-z0-9-]+)\) ([\d.]+)%, var\((--[a-z0-9-]+)\)\)/);
  if (mixMatch) {
    return mix(resolveToken(mixMatch[1], tokens), resolveToken(mixMatch[3], tokens), Number(mixMatch[2]) / 100);
  }
  return parseColor(value);
}

/** A token that may be an rgba() overlay on the surface. */
function overSurface(name: string, tokens: Record<string, string>): Rgb {
  const value = tokens[name];
  if (value.startsWith("rgba")) {
    const alpha = Number(value.match(/[\d.]+/g)?.[3] ?? 1);
    return mix(resolveToken(name.replace(/-bg$/, ""), tokens), resolveToken("--bg-surface", tokens), alpha);
  }
  return resolveToken(name, tokens);
}

function derivedTokens(): Record<string, string> {
  const root = block(stylesCss, ":root");
  const tokens: Record<string, string> = {};
  for (const match of root.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)) {
    tokens[match[1]] = match[2].trim();
  }
  return tokens;
}

describe("contrast (DEC-CP-018)", () => {
  const derived = derivedTokens();

  it("defines the derived foregrounds without touching the specification tokens", () => {
    for (const token of [
      "--status-ok-text",
      "--status-warn-text",
      "--status-error-text",
      "--dikw-data-text",
      "--dikw-insight-text",
      "--dikw-action-text",
      "--text-muted-aa",
      "--dikw-action-strong",
      "--dikw-action-strong-hover",
    ]) {
      expect(derived[token], token).toMatch(/^color-mix\(in srgb, var\(--[a-z-]+\) [\d.]+%, var\(--[a-z-]+\)\)$/);
    }
    // The specification palette itself is unchanged.
    expect(themesCss).toContain("--status-ok: #059669");
    expect(themesCss).toContain("--dikw-action: #ea580c");
  });

  it("keeps every coloured text pair at or above 4.5:1 in all three themes", () => {
    for (const { id } of ALEMBIC_THEMES) {
      const tokens = { ...themeTokens(id), ...derived };
      const surface = resolveToken("--bg-surface", tokens);
      const subtle = resolveToken("--bg-surface-subtle", tokens);
      const pairs: Array<[string, Rgb, Rgb]> = [];
      for (const status of ["--status-ok", "--status-warn", "--status-error"]) {
        pairs.push([
          `${status} text on its 12% pill`,
          resolveToken(`${status}-text`, tokens),
          mix(resolveToken(status, tokens), surface, 0.12),
        ]);
        pairs.push([
          `${status} text on its 14% pill`,
          resolveToken(`${status}-text`, tokens),
          mix(resolveToken(status, tokens), surface, 0.14),
        ]);
      }
      pairs.push(
        ["data text on the data background", resolveToken("--dikw-data-text", tokens), overSurface("--dikw-data-bg", tokens)],
        ["data text on the surface", resolveToken("--dikw-data-text", tokens), surface],
        ["insight text on the insight background", resolveToken("--dikw-insight-text", tokens), overSurface("--dikw-insight-bg", tokens)],
        ["action text on the action background", resolveToken("--dikw-action-text", tokens), overSurface("--dikw-action-bg", tokens)],
        ["info text on the info background", resolveToken("--dikw-info", tokens), overSurface("--dikw-info-bg", tokens)],
        ["muted text on the surface", resolveToken("--text-muted-aa", tokens), surface],
        ["muted text on the subtle surface", resolveToken("--text-muted-aa", tokens), subtle],
        ["secondary text on the surface", resolveToken("--text-secondary", tokens), surface],
        ["primary text on the surface", resolveToken("--text-primary", tokens), surface],
        ["primary button label", resolveToken("--dikw-action-fg", tokens), resolveToken("--dikw-action-strong", tokens)],
        ["primary button label on hover", resolveToken("--dikw-action-fg", tokens), resolveToken("--dikw-action-strong-hover", tokens)],
        ["danger button label", resolveToken("--status-error-text", tokens), subtle],
      );
      for (const [label, foreground, background] of pairs) {
        expect(contrast(foreground, background), `${id}: ${label}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("uses the derived foregrounds for coloured text", () => {
    expect(block(stylesCss, ".pill-ok")).toContain("var(--status-ok-text)");
    expect(block(stylesCss, ".pill-warn")).toContain("var(--status-warn-text)");
    expect(block(stylesCss, ".pill-error")).toContain("var(--status-error-text)");
    expect(block(stylesCss, ".cp-button-primary")).toContain("var(--dikw-action-strong)");
    expect(block(stylesCss, ".cp-button-danger")).toContain("var(--status-error-text)");
    expect(block(stylesCss, ".nav-item.is-active")).toContain("var(--dikw-insight-text)");
    // Text colours never use the raw tokens; borders and backgrounds may.
    expect(stylesCss).not.toMatch(/(?<![-\w])color:\s*var\(--status-(ok|warn|error)\)/);
    expect(stylesCss).not.toMatch(/(?<![-\w])color:\s*var\(--dikw-(data|insight|action)\)/);
    expect(stylesCss).not.toMatch(/(?<![-\w])color:\s*var\(--text-muted\)/);
  });
});

describe("responsive and motion contract", () => {
  it("keeps interactive targets at least 32 px high", () => {
    expect(derivedTokens()["--target-min-height"]).toBe("32px");
    for (const selector of [".cp-button", ".nav-item", ".app-switch", ".app-bell"]) {
      expect(block(stylesCss, selector), selector).toContain("min-height: var(--target-min-height)");
    }
  });

  it("collapses the navigation at 1180 px and turns the rail into a sheet at 900 px", () => {
    const medium = stylesCss.slice(stylesCss.indexOf("@media (max-width: 1180px)"));
    expect(medium).toContain(".nav-label");
    expect(medium).toContain("grid-template-columns: 64px");
    const narrow = stylesCss.slice(stylesCss.indexOf("@media (max-width: 900px)"));
    expect(narrow).toContain(".app-rail.is-sheet");
    // The context switchers stay reachable on narrow screens.
    expect(narrow).not.toMatch(/\.app-crumbs\s*\{[^}]*display:\s*none/);
    expect(narrow).toContain(".app-crumbs .crumb-sep");
    expect(narrow).toContain("position: fixed");
    expect(narrow).toContain("position: sticky");
    expect(narrow).toContain("left: 0");
  });

  it("disables transitions and animations when motion is reduced", () => {
    const reduced = stylesCss.slice(stylesCss.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reduced).toContain("transition: none");
    expect(reduced).toContain("animation: none");
    for (const selector of ["body", ".overlay", ".dialog", ".palette", ".app-rail", ".cp-canvas", ".skeleton-row"]) {
      expect(reduced, selector).toContain(selector);
    }
  });
});

function mockViewport(compact: boolean) {
  const listeners: Array<(event: MediaQueryListEvent) => void> = [];
  const matchMedia = vi.fn((query: string) => ({
    matches: compact && query.includes("max-width: 900px"),
    media: query,
    onchange: null,
    addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => listeners.push(listener),
    removeEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => {
      const index = listeners.indexOf(listener);
      if (index >= 0) listeners.splice(index, 1);
    },
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
  vi.stubGlobal("matchMedia", matchMedia);
  return {
    matchMedia,
    change(matches: boolean) {
      for (const listener of [...listeners]) {
        listener({ matches } as MediaQueryListEvent);
      }
    },
  };
}

const insight: Insight = {
  tone: "warn",
  sentences: ["One approval is waiting."],
  signals: [{ label: "Open", value: "1", tone: "warn" }],
};

const actions: RailAction[] = [
  { id: "primary", label: "Add asset", kind: "primary", onClick: vi.fn() },
  { id: "secondary", label: "New project", kind: "secondary", onClick: vi.fn() },
];

function renderShell() {
  return render(
    <AppShell
      topBar={<span>top</span>}
      nav={
        <NavRail
          items={SECTIONS.map((section) => ({ id: section.id, label: section.label, group: section.group }))}
          active="workspace"
          onSelect={vi.fn()}
        />
      }
      rail={<ActionRail insight={insight} actions={actions} facts={[{ label: "Project", value: "retail" }]} />}
    >
      <p>content</p>
    </AppShell>,
  );
}

describe("responsive rail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the full rail on wide screens", () => {
    mockViewport(false);
    renderShell();
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    expect(rail).toHaveClass("app-rail");
    expect(rail).not.toHaveClass("is-sheet");
    expect(screen.getByLabelText("Insight")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /more actions/i })).not.toBeInTheDocument();
  });

  it("keeps the primary action visible in the bottom sheet and expands on demand", () => {
    mockViewport(true);
    renderShell();
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    expect(rail).toHaveClass("app-rail", "is-sheet", "is-collapsed");
    expect(screen.getByRole("button", { name: "Add asset" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Insight")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New project" })).not.toBeInTheDocument();

    const toggle = screen.getByRole("button", { name: /more actions/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(rail).toHaveClass("is-expanded");
    expect(screen.getByLabelText("Insight")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New project" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /hide details/i }));
    expect(screen.queryByLabelText("Insight")).not.toBeInTheDocument();
  });

  it("follows a viewport change", () => {
    const viewport = mockViewport(false);
    renderShell();
    expect(screen.queryByRole("button", { name: /more actions/i })).not.toBeInTheDocument();
    act(() => viewport.change(true));
    expect(screen.getByRole("button", { name: /more actions/i })).toBeInTheDocument();
  });
});

describe("navigation names", () => {
  it("keeps an accessible name and a glyph when the labels collapse", () => {
    render(
      <NavRail
        items={SECTIONS.map((section) => ({ id: section.id, label: section.label, group: section.group }))}
        active="workspace"
        onSelect={vi.fn()}
      />,
    );
    for (const section of SECTIONS) {
      const button = screen.getByRole("button", { name: section.label });
      expect(button).toHaveAttribute("title", section.label);
      expect(button.querySelector(".nav-glyph")).toHaveTextContent(section.label.charAt(0).toUpperCase());
    }
  });
});

describe("focus management", () => {
  it("keeps Tab inside the command palette", () => {
    render(<CommandPalette open items={[{ id: "a", group: "Navigate", label: "Workspace", onSelect: vi.fn() }]} onClose={vi.fn()} />);
    const input = screen.getByLabelText(/search datasets, pipelines, insights and actions/i);
    expect(document.activeElement).toBe(input);
    expect(fireEvent.keyDown(document, { key: "Tab" })).toBe(false);
    expect(document.activeElement).toBe(input);
  });

  it("keeps focus in a field while the parent re-renders", () => {
    function Harness() {
      const [value, setValue] = useState("");
      return (
        <Dialog open title="New thing" onClose={() => undefined}>
          <input aria-label="First" />
          <input aria-label="Second" value={value} onChange={(event) => setValue(event.target.value)} />
        </Dialog>
      );
    }
    render(<Harness />);
    const second = screen.getByLabelText("Second");
    second.focus();
    fireEvent.change(second, { target: { value: "abc" } });
    expect(second).toHaveValue("abc");
    expect(document.activeElement).toBe(second);
  });

  it("wraps Tab inside a dialog and returns focus to the trigger", () => {
    const onClose = vi.fn();
    render(
      <>
        <button type="button">open</button>
        <Dialog open title="New thing" onClose={onClose}>
          <input aria-label="First" />
          <input aria-label="Second" />
        </Dialog>
      </>,
    );
    const first = screen.getByLabelText("First");
    const second = screen.getByLabelText("Second");
    const close = screen.getByRole("button", { name: "Close" });
    expect(document.activeElement).toBe(first);

    second.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(close);
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(close);
  });
});

describe("states", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders skeleton rows with a status label", () => {
    render(<SkeletonRows label="Loading products" rows={4} />);
    const status = screen.getByRole("status", { name: "Loading products" });
    expect(status).toHaveTextContent(/loading products/i);
    expect(status.querySelectorAll(".skeleton-row")).toHaveLength(4);
  });

  it("shows skeleton rows while the catalog loads", () => {
    render(<CatalogView cards={[]} loading />);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent(/loading catalog/i);
    expect(status.querySelectorAll(".skeleton-row").length).toBeGreaterThan(0);
  });

  it("dismisses the success notice after six seconds", () => {
    vi.useFakeTimers();
    const onDismiss = vi.fn();
    render(<Notice message="Project created." onDismiss={onDismiss} />);
    expect(screen.getByRole("status")).toHaveTextContent("Project created.");
    act(() => {
      vi.advanceTimersByTime(5999);
    });
    expect(onDismiss).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("focuses the table search with the slash key", () => {
    render(<CatalogView cards={[]} />);
    const search = screen.getByLabelText(/search products/i);
    expect(document.activeElement).not.toBe(search);
    expect(fireEvent.keyDown(document, { key: "/" })).toBe(false);
    expect(document.activeElement).toBe(search);
    // Typing a slash inside a control is left alone.
    expect(fireEvent.keyDown(search, { key: "/" })).toBe(true);
    expect(document.activeElement).toBe(search);
  });
});
