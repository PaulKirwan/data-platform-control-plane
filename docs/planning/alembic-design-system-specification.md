# Alembic — Control Plane Design System Specification

> **Identity:** Alembic is an open-source data platform control plane built around the **Data → Information → Insight → Action (DIKW)** distillation arc. **Core Principle:** Color and visual weight are earned as data moves up the DIKW stack. Raw data stays quiet and monospaced; structured information adds crisp borders; insights gain cool clarity; actions claim the single highest-contrast accent.

---

## 1. Brand & Theming Architecture

All three themes are first-class, end-user switchable options persisted in `localStorage` and applied via a `data-theme` attribute on `<html>`.

| Theme ID (`data-theme`) | Display Name | Mode | Visual Character |
| :--- | :--- | :--- | :--- |
| `optical-prism` | **Optical Prism** | Light (Default) | Crisp architectural drafting paper; monochrome raw layer resolving into optical blue & signal orange. |
| `mission-control` | **Mission Control** | Dark | Low-glare slate telemetry; muted raw logs receding behind teal insights and amber/emerald actions. |
| `architectural-atelier` | **Architectural Atelier** | Warm Light | Calm editorial briefing book; stone surfaces, serif insight headlines, mineral teal & burnt ochre accents. |

### Zero-Flash Initialization

Include this inline script in `<head>` before stylesheets render to prevent a flash of the wrong theme:

```html
<script>
  (function () {
    const saved = localStorage.getItem('alembic-theme');
    const valid = ['optical-prism', 'mission-control', 'architectural-atelier'];
    const theme = valid.includes(saved) ? saved : 'optical-prism';
    document.documentElement.setAttribute('data-theme', theme);
  })();
</script>
```

---

## 2. CSS Design Tokens (`tokens.css`)

```css
/* ==========================================================================
   BASE / SHARED TOKENS
   ========================================================================== */
:root {
  --font-sans: 'Inter', 'Geist Sans', system-ui, -apple-system, sans-serif;
  --font-mono: 'IBM Plex Mono', 'JetBrains Mono', 'Fira Code', ui-monospace, monospace;
  --font-insight: var(--font-sans);

  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-lg: 8px;
  --radius-pill: 9999px;

  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-6: 24px;
  --space-8: 32px;

  --border-width: 1px;
  --row-height-compact: 30px;
  --row-height-default: 40px;

  /* Transition for smooth theme switching */
  --theme-transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}

/* ==========================================================================
   THEME 1: OPTICAL PRISM (Light / Default)
   ========================================================================== */
:root,
[data-theme='optical-prism'] {
  color-scheme: light;

  --bg-canvas: #f8fafc;
  --bg-surface: #ffffff;
  --bg-surface-subtle: #f1f5f9;
  --bg-surface-elevated: #ffffff;

  --border-default: #e2e8f0;
  --border-strong: #cbd5e1;

  --text-primary: #0f172a;
  --text-secondary: #475569;
  --text-muted: #64748b;

  /* DIKW Semantic Colors */
  --dikw-data: #64748b;          /* Slate 500 — quiet monochrome */
  --dikw-data-bg: #f1f5f9;
  --dikw-info: #334155;          /* Slate 700 — structural */
  --dikw-info-bg: #e2e8f0;
  --dikw-insight: #0284c7;       /* Optical Blue */
  --dikw-insight-bg: #e0f2fe;
  --dikw-action: #ea580c;        /* Signal Orange — reserved for CTAs/triggers */
  --dikw-action-hover: #c2410c;
  --dikw-action-bg: #ffedd5;
  --dikw-action-fg: #ffffff;

  /* Status */
  --status-ok: #059669;
  --status-warn: #d97706;
  --status-error: #dc2626;

  --shadow-card: 0 1px 2px rgba(15, 23, 42, 0.04);
  --grid-dot-color: rgba(100, 116, 139, 0.16);
}

/* ==========================================================================
   THEME 2: MISSION CONTROL (Dark / Observability)
   ========================================================================== */
[data-theme='mission-control'] {
  color-scheme: dark;

  --font-sans: 'Geist Sans', 'Inter', system-ui, -apple-system, sans-serif;
  --font-mono: 'JetBrains Mono', 'IBM Plex Mono', ui-monospace, monospace;

  --bg-canvas: #0b0f14;
  --bg-surface: #131922;
  --bg-surface-subtle: #0f141c;
  --bg-surface-elevated: #19212c;

  --border-default: #1f2937;
  --border-strong: #334155;

  --text-primary: #e6edf3;
  --text-secondary: #94a3b8;
  --text-muted: #6b7280;

  /* DIKW Semantic Colors */
  --dikw-data: #6b7280;          /* Quiet telemetry gray */
  --dikw-data-bg: #161d27;
  --dikw-info: #94a3b8;          /* Structured slate */
  --dikw-info-bg: #1e293b;
  --dikw-insight: #2dd4bf;       /* Signal Teal */
  --dikw-insight-bg: rgba(45, 212, 191, 0.12);
  --dikw-action: #f59e0b;        /* Amber */
  --dikw-action-hover: #d97706;
  --dikw-action-bg: rgba(245, 158, 11, 0.14);
  --dikw-action-fg: #0b0f14;

  /* Status */
  --status-ok: #10b981;
  --status-warn: #fbbf24;
  --status-error: #f87171;

  --shadow-card: none;
  --grid-dot-color: rgba(148, 163, 184, 0.08);
}

/* ==========================================================================
   THEME 3: ARCHITECTURAL ATELIER (Warm Editorial Light)
   ========================================================================== */
[data-theme='architectural-atelier'] {
  color-scheme: light;

  --font-insight: 'Newsreader', 'Source Serif 4', Georgia, serif;
  --font-mono: 'Fira Code', 'IBM Plex Mono', ui-monospace, monospace;

  --bg-canvas: #f4f1ea;
  --bg-surface: #faf8f4;
  --bg-surface-subtle: #ede8dd;
  --bg-surface-elevated: #fdfcfa;

  --border-default: #ded8cc;
  --border-strong: #c8bfb0;

  --text-primary: #1c1917;
  --text-secondary: #57534e;
  --text-muted: #78716c;

  /* DIKW Semantic Colors */
  --dikw-data: #78716c;          /* Warm stone */
  --dikw-data-bg: #ede8dd;
  --dikw-info: #44403c;          /* Deep ink */
  --dikw-info-bg: #e7e1d5;
  --dikw-insight: #0f766e;       /* Mineral Teal */
  --dikw-insight-bg: rgba(15, 118, 110, 0.1);
  --dikw-action: #b45309;        /* Burnt Ochre */
  --dikw-action-hover: #92400e;
  --dikw-action-bg: rgba(180, 83, 9, 0.12);
  --dikw-action-fg: #faf8f4;

  /* Status */
  --status-ok: #15803d;
  --status-warn: #b45309;
  --status-error: #b91c1c;

  --shadow-card: 0 1px 2px rgba(28, 25, 23, 0.05);
  --grid-dot-color: rgba(120, 113, 108, 0.18);
}

/* Global base resets */
body {
  background-color: var(--bg-canvas);
  color: var(--text-primary);
  font-family: var(--font-sans);
  transition: var(--theme-transition);
}

/* Enforce tabular numbers on all telemetry & metrics */
.metric,
.data-table td,
code,
pre {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

/* Subtle dot-grid canvas for DAG / lineage views */
.canvas-dot-grid {
  background-image: radial-gradient(var(--grid-dot-color) 1px, transparent 1px);
  background-size: 24px 24px;
}
```

---

## 3. DIKW Layout & Visual Rules

The control plane layout must physically embody the **Data → Information → Insight → Action** flow so users understand where they are in the stack within 2 seconds:

1. **Data (Bottom / Left — Quiet):**
   * Use `--dikw-data` and `--font-mono`.
   * Compact density (`--row-height-compact`). Applies to raw tables, Kafka topics, Iceberg snapshots, logs, and raw schemas.
2. **Information (Middle-Left — Structured):**
   * Use `--dikw-info` with crisp 1px `--border-default` framing.
   * Applies to lineage DAGs, data contracts, quality gates, and SLA status matrices.
3. **Insight (Center / Top — Elevated):**
   * Use `--dikw-insight` and `--font-insight` (switches to serif automatically in `architectural-atelier`).
   * Applies to anomaly callouts, trend diffs, plain-English summaries, and confidence scores.
4. **Action (Right / Primary — Decisive):**
   * Reserve `--dikw-action` **strictly** for interactive triggers: approve/reject remediation, run job, open PR, trigger webhook, or acknowledge alert. Never use `--dikw-action` for decorative badges or static charts.

### Signature Component: The 4-Stage DIKW Rail

Every pipeline/asset header should render a minimal 4-segment horizontal progress rail:

```text
[ RAW ]  →  [ CURATED ]  →  [ DERIVED ]  →  [ ACTIONED ]
  data          info          insight          action
```

* Completed/active stages fill with their corresponding `--dikw-*` token.
* Pending stages render in `--border-default` with `--text-muted` labels.

---

## 4. Theme Switcher Implementation (TypeScript)

```ts
export type AlembicTheme =
  | 'optical-prism'
  | 'mission-control'
  | 'architectural-atelier';

const STORAGE_KEY = 'alembic-theme';

export const ALEMBIC_THEMES: ReadonlyArray<{
  id: AlembicTheme;
  label: string;
  description: string;
}> = [
  {
    id: 'optical-prism',
    label: 'Optical Prism',
    description: 'Light, crisp architectural contrast',
  },
  {
    id: 'mission-control',
    label: 'Mission Control',
    description: 'Dark, low-glare telemetry',
  },
  {
    id: 'architectural-atelier',
    label: 'Architectural Atelier',
    description: 'Warm editorial briefing book',
  },
];

export function getTheme(): AlembicTheme {
  const stored = localStorage.getItem(STORAGE_KEY);
  return ALEMBIC_THEMES.some((t) => t.id === stored)
    ? (stored as AlembicTheme)
    : 'optical-prism';
}

export function setTheme(theme: AlembicTheme): void {
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem(STORAGE_KEY, theme);
}
```

---

## 5. Rules for Coding Agents

1. **No hard-coded hex colors** inside components. Every background, border, text, and status value must reference a `var(--...)` token.
2. **Tabular numerals everywhere** in tables, KPI counters, timestamps, and latency readouts to prevent layout jitter on live updates.
3. **One Action accent rule:** Do not dilute `--dikw-action`. If a button is secondary or navigational, style it with `--bg-surface-subtle` and `--border-default`.
4. **Keyboard-first control plane:** Support `Cmd+K` / `Ctrl+K` command palette navigation across datasets, pipelines, insights, and theme switching.