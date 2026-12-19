# Alembic — Control Plane Design System & Theme Specification

> **Superseded on 2026-12-19** by [`alembic-design-system-specification.md`](alembic-design-system-specification.md), which renames several tokens and adds the spacing and density scale, the DIKW layout rules, the 4-stage rail and the command palette requirement. Kept for history; do not implement from this file.

> **Purpose:** This specification is written for an AI coding agent or frontend engineer building the **Alembic** open-source data platform web control plane. Follow these tokens, architectural rules, and component guidelines precisely to preserve the **Data → Information → Insight → Action (DIKW)** identity across all three end-user switchable themes.

---

## 1. Brand Identity & Core Metaphor

* **Product Name:** Alembic (CLI alias: `alembicctl` / `alb`)
* **Metaphor:** Chemical distillation—taking raw, noisy **Data**, refining it into structured **Information**, distilling clear **Insights**, and triggering decisive **Actions**.
* **Visual Rule ("Earned Color"):** Color is never purely decorative. Raw data layers remain muted and monospaced; structural borders appear at the information layer; cool optical/mineral accents highlight insights; warm/high-contrast signal accents are reserved strictly for **actions, alerts, and primary CTAs**.

---

## 2. Theme Architecture (End-User Switchable)

Implement all three themes using CSS custom properties scoped to a `data-theme` attribute on the root `<html>` element:

* `data-theme="optical-prism"` *(Default — Light, Precision, High Clarity)*
* `data-theme="mission-control"` *(Dark, Low-Glare, High-Density Observability)*
* `data-theme="architectural-atelier"` *(Warm Neutral, Editorial, Calm)*

Persist the user's selection in `localStorage` under the key `alembic-theme`, falling back to `optical-prism` (or respecting `prefers-color-scheme: dark` -> `mission-control` on first visit).

---

## 3. Complete CSS Design Tokens

Include this in your global stylesheet (e.g., `src/styles/themes.css`):

```css
/* ==========================================================================
   ALEMBIC DESIGN TOKENS
   Supports: optical-prism | mission-control | architectural-atelier
   ========================================================================== */

:root,
[data-theme="optical-prism"] {
  /* Brand / Theme Meta */
  color-scheme: light;

  /* Surfaces & Borders */
  --bg-canvas: #F8FAFC;
  --bg-surface: #FFFFFF;
  --bg-surface-elevated: #FFFFFF;
  --bg-surface-muted: #F1F5F9;
  --border-subtle: #E2E8F0;
  --border-strong: #CBD5E1;

  /* Typography Ink */
  --text-primary: #0F172A;
  --text-secondary: #334155;
  --text-muted: #64748B;
  --text-inverse: #FFFFFF;

  /* DIKW Stage Accents */
  --dikw-data: #64748B;           /* Monochrome Slate */
  --dikw-data-bg: #F1F5F9;
  --dikw-info: #334155;           /* Structural Slate */
  --dikw-info-bg: #E2E8F0;
  --dikw-insight: #0284C7;        /* Optical Blue */
  --dikw-insight-bg: #E0F2FE;
  --dikw-action: #EA580C;         /* Signal Orange */
  --dikw-action-hover: #C2410C;
  --dikw-action-bg: #FFEDD5;

  /* Semantic Status */
  --status-healthy: #059669;
  --status-healthy-bg: #ECFDF5;
  --status-warning: #D97706;
  --status-warning-bg: #FFFBEB;
  --status-error: #DC2626;
  --status-error-bg: #FEF2F2;

  /* Typography Families */
  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-heading: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-mono: 'IBM Plex Mono', ui-monospace, SFMono-Regular, monospace;

  /* Structural Geometry */
  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-lg: 8px;
  --shadow-card: none;
  --border-width: 1px;

  /* Optional Lineage / DAG Canvas Grid */
  --canvas-grid-color: #CBD5E1;
}

[data-theme="mission-control"] {
  color-scheme: dark;

  /* Surfaces & Borders */
  --bg-canvas: #0B0F14;
  --bg-surface: #131922;
  --bg-surface-elevated: #1A222E;
  --bg-surface-muted: #0E131A;
  --border-subtle: #1F2937;
  --border-strong: #374151;

  /* Typography Ink */
  --text-primary: #E6EDF3;
  --text-secondary: #9CA3AF;
  --text-muted: #6B7280;
  --text-inverse: #0B0F14;

  /* DIKW Stage Accents */
  --dikw-data: #6B7280;           /* Quiet Gray */
  --dikw-data-bg: #161E29;
  --dikw-info: #94A3B8;           /* Cool Slate */
  --dikw-info-bg: #1E293B;
  --dikw-insight: #2DD4BF;        /* Signal Teal / Cyan */
  --dikw-insight-bg: rgba(45, 212, 191, 0.12);
  --dikw-action: #F59E0B;         /* Amber */
  --dikw-action-hover: #D97706;
  --dikw-action-bg: rgba(245, 158, 11, 0.14);

  /* Semantic Status */
  --status-healthy: #10B981;
  --status-healthy-bg: rgba(16, 185, 129, 0.12);
  --status-warning: #FBBF24;
  --status-warning-bg: rgba(251, 191, 36, 0.12);
  --status-error: #F87171;
  --status-error-bg: rgba(248, 113, 113, 0.12);

  /* Typography Families */
  --font-sans: 'Geist Sans', 'Inter', -apple-system, sans-serif;
  --font-heading: 'Geist Sans', 'Inter', -apple-system, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;

  /* Structural Geometry */
  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-lg: 8px;
  --shadow-card: 0 1px 0 rgba(255, 255, 255, 0.03) inset;
  --border-width: 1px;

  /* Lineage / DAG Canvas Grid */
  --canvas-grid-color: #1F2937;
}

[data-theme="architectural-atelier"] {
  color-scheme: light;

  /* Surfaces & Borders */
  --bg-canvas: #F4F1EA;           /* Warm Stone */
  --bg-surface: #FAF8F4;          /* Warm Alabaster */
  --bg-surface-elevated: #FFFFFF;
  --bg-surface-muted: #ECE7DC;
  --border-subtle: #DED8CC;
  --border-strong: #C5BDB0;

  /* Typography Ink */
  --text-primary: #1C1917;        /* Warm Ink */
  --text-secondary: #44403C;
  --text-muted: #78716C;
  --text-inverse: #FAF8F4;

  /* DIKW Stage Accents */
  --dikw-data: #78716C;           /* Stone Gray */
  --dikw-data-bg: #ECE7DC;
  --dikw-info: #44403C;           /* Deep Stone */
  --dikw-info-bg: #E5E0D5;
  --dikw-insight: #0F766E;        /* Deep Mineral Teal */
  --dikw-insight-bg: rgba(15, 118, 110, 0.10);
  --dikw-action: #B45309;         /* Burnt Ochre */
  --dikw-action-hover: #92400E;
  --dikw-action-bg: rgba(180, 83, 9, 0.12);

  /* Semantic Status */
  --status-healthy: #15803D;
  --status-healthy-bg: rgba(21, 128, 61, 0.10);
  --status-warning: #B45309;
  --status-warning-bg: rgba(180, 83, 9, 0.10);
  --status-error: #B91C1C;
  --status-error-bg: rgba(185, 28, 28, 0.10);

  /* Typography Families */
  --font-sans: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-heading: 'Newsreader', 'Source Serif 4', Georgia, serif;
  --font-mono: 'Fira Code', ui-monospace, SFMono-Regular, monospace;

  /* Structural Geometry */
  --radius-sm: 3px;
  --radius-md: 4px;
  --radius-lg: 6px;
  --shadow-card: none;
  --border-width: 1px;

  /* Lineage / DAG Canvas Grid */
  --canvas-grid-color: #D6CFC1;
}
```

---

## 4. Font Loading (Google Fonts)

Load these families in `index.html` or via `@fontsource` packages so every theme renders with its authentic voice:

* **UI Sans:** `Inter` (400, 500, 600, 700), `Geist Sans` (optional for Mission Control)
* **Atelier Headings:** `Newsreader` (400, 500, 600) or `Source Serif 4`
* **Monospace:** `IBM Plex Mono` (400, 500), `JetBrains Mono` (400, 500), `Fira Code` (400, 500)

Always apply `font-variant-numeric: tabular-nums;` to numeric KPIs, timestamps, row counts, latency metrics, and table columns so live updates never cause horizontal layout jitter.

---

## 5. Layout Hierarchy & DIKW Signature Components

Encode the **Data → Information → Insight → Action** arc directly into the