# Alembic Control Plane — UX design (DIKW layout, revised design system)

- date: 2026-12-19
- status: design proposal for review; no application code changed
- inputs: `docs/planning/alembic-design-system-specification.md` (new, authoritative),
  `docs/planning/alembic-design-system-theme-specification.md` (earlier, superseded),
  the implemented theme layer (`CP-T-100`), and the running UI
- prototype: `docs/planning/ux-prototype/index.html` (static, three themes, ⌘K)

## 1. Review of the new guide

The new specification is complete and supersedes the earlier theme
specification. It keeps the three themes and the DIKW idea, renames several
tokens, adds a spacing and density scale, and adds rules the current UI does
not follow yet.

### 1.1 Token changes against the implemented theme layer

| Implemented (old guide) | New guide | Effect |
| :--- | :--- | :--- |
| `--bg-surface-muted` | `--bg-surface-subtle` | rename |
| `--border-subtle` | `--border-default` | rename |
| `--status-healthy` / `-warning` / `-error` and `*-bg` | `--status-ok` / `-warn` / `-error`, no background tokens | status backgrounds must be derived (`color-mix`) or added as an extension |
| `--text-inverse` | `--dikw-action-fg` | action buttons only |
| `--font-heading` | `--font-insight` | insight text (serif in Atelier), not all headings |
| `--canvas-grid-color` | `--grid-dot-color` + `.canvas-dot-grid` | dot grid via radial gradient |
| `--shadow-card: none` (Prism) | `0 1px 2px rgba(15, 23, 42, 0.04)` | cards gain a hairline shadow |
| — | `--radius-pill`, `--space-1…8`, `--row-height-compact/default`, `--theme-transition` | new scale tokens |
| `--text-secondary` `#334155` | `#475569` (Prism) | slightly lighter secondary text |

### 1.2 Behaviour and rules that are new or different

1. **Zero-flash initialisation.** An inline script in `<head>` sets
   `data-theme` before stylesheets render. The current build applies the theme
   in `main.tsx`, so a stored dark theme can flash light.
2. **No `prefers-color-scheme` fallback.** The new guide defaults to
   `optical-prism` unless a theme is stored; the earlier guide (and the current
   `theme.ts`) falls back to `mission-control` on a dark first visit. Decision
   needed.
3. **Theme API.** `getTheme()` / `setTheme()` with `ALEMBIC_THEMES`
   (id, label, description). The current module exposes
   `resolveInitialTheme` / `applyTheme` / `persistTheme`; behaviour is
   compatible, names are not.
4. **DIKW layout rules.** Data bottom/left and quiet, information
   middle-left and bordered, insight centre/top and elevated, action
   right/primary. Compact density for raw tables, logs and schemas.
5. **Signature component: the 4-stage DIKW rail** on every pipeline/asset
   header (`RAW → CURATED → DERIVED → ACTIONED`).
6. **One action accent.** `--dikw-action` only for interactive triggers;
   secondary and navigational controls use `--bg-surface-subtle` and
   `--border-default`.
7. **Keyboard-first.** `Cmd+K` / `Ctrl+K` command palette across datasets,
   pipelines, insights and theme switching.
8. **Tabular numerals** on `.metric`, `.data-table td`, `code`, `pre`.
9. **Fonts.** `Geist Sans` is first in Mission Control; `Newsreader` is the
   insight face in Atelier. `Geist Sans` is not bundled today.

### 1.3 Conflicts to resolve before implementation

| # | Conflict | Recommendation |
| :--- | :--- | :--- |
| C1 | Two guides in `docs/planning/` | Treat the new specification as authoritative; add a "superseded" banner to the earlier file |
| C2 | `prefers-color-scheme` fallback | Follow the new guide (no fallback) unless product wants the dark first visit; if kept, the inline script must implement it |
| C3 | Status background tokens removed | Derive with `color-mix(in srgb, var(--status-ok) 12%, transparent)`; no new literals |
| C4 | `--font-insight` scope | Headings stay `--font-sans`; reserve the insight face for insight callouts, summaries and confidence |
| C5 | `Geist Sans` | Bundle `@fontsource/geist-sans` or accept the Inter fallback and note it |

## 2. UX principles

1. **The screen is the DIKW stack.** Where a thing sits and how loud it is
   tells the user what kind of thing it is: raw data, structured information,
   an insight, or an action.
2. **One primary action per context.** Everything else is secondary or
   navigational.
3. **Quiet by default.** Raw layers are compact, monospaced and muted; colour
   is earned as data moves up the stack.
4. **Keyboard-first.** Everything reachable from the palette; shortcuts for the
   five sections.
5. **Context stays visible.** Project, workspace, environment and the current
   asset never leave the top bar.
6. **Honest states.** Empty, loading, error and permission-denied states are
   designed, not afterthoughts; server-side authorization is reflected as
   read-only affordances.

## 3. Information architecture

```
Alembic
├── Workspace        author: projects, workspaces, assets, topology canvas
├── Catalog          products, trust cards, lineage, compatibility
├── Deployments      plans, gates, approvals, apply/rollback, history
├── Tasks            human workflow tasks (inbox), audit trail
└── Access           principal, profiles, permissions, service principals
```

Global: project/workspace switcher, environment selector, command palette,
theme switcher, identity, task notifications.

## 4. App shell

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ ◆ Alembic   project / workspace / asset        [ Search …  ⌘K ]  env  ✉ 1  Alice │ 56px
├───────────┬───────────────────────────────────────────────┬───────────────────┤
│ AUTHOR    │  Orders Database   [database]  ● trusted        │ INSIGHT           │
│ ● Workspace│  RAW → CURATED → DERIVED → ACTIONED            │ plain-English     │
│ ○ Catalog │  id · owner · contract · SLA                   │ summary + conf.   │
│ OPERATE   │  ┌ Topology (dot grid) ──────────────────────┐ │ ACTIONS           │
│ ○ Deploy… │  │  [node] ──source:iceberg-rest── [node]    │ │ [Request plan]    │
│ ○ Tasks 1 │  └───────────────────────────────────────────┘ │ [Record obs.]     │
│ ○ Access  │  ┌ Recent runs (compact table) ─────────────┐ │ [Open contract]   │
│           │  └───────────────────────────────────────────┘ │ facts · approval  │
│ Theme ▾   │                                                │                   │
└───────────┴───────────────────────────────────────────────┴───────────────────┘
   216px                       fluid                              320px
```

- **Top bar**: brand, breadcrumbs (project / workspace / current), palette
  trigger, environment chip, task bell with count, identity.
- **Left rail**: five sections grouped Author / Operate, task badge, theme
  menu at the bottom. Collapses to icons under 1180 px.
- **Main**: context header (title, kind chip, status, DIKW rail, meta), then
  the view.
- **Right rail**: contextual insight callout, the actions for the selected
  entity (one primary), and a few facts. Hidden under 900 px, where actions
  move to a bottom sheet.

## 5. DIKW mapping

| Layer | Tokens | Density | Components | Where |
| :--- | :--- | :--- | :--- | :--- |
| Data | `--dikw-data`, `--font-mono` | compact rows (30 px) | ids, run logs, raw tables, schema fields, permission chips | bottom/left, inside panels |
| Information | `--dikw-info`, `--border-default` | default rows (40 px) | topology canvas, contracts, quality gates, SLA matrix, plan steps | middle |
| Insight | `--dikw-insight`, `--font-insight` | — | plain-English summary, confidence, anomaly and trend callouts, DIKW rail current stage | top of main and top of rail |
| Action | `--dikw-action` | — | approve/reject, request plan/apply/rollback, record observation, sign in | right rail, one primary per context |

## 6. Component specs

### 6.1 Context header and DIKW rail
Title (20 px, 650), kind chip (mono, data layer), status pill, then the rail:
four pill segments with a state dot and a small layer label
(`RAW data → CURATED info → DERIVED insight → ACTIONED action`). Completed
stages use `--dikw-data`/`--dikw-info`, the current stage uses its layer accent
(insight or action), pending stages use `--border-default` with muted labels.
Meta row: id (mono), owner, contract/version, SLA. For deployments the rail
maps to `PLANNED → GATED → APPROVED → APPLIED`.

### 6.2 Insight callout
Border and background from `--dikw-insight` (35 % / 12 % mixes), label
"INSIGHT", one or two sentences in `--font-insight` at 16 px, confidence and
window in mono. Content is generated from the trust and deployment facts
already returned by the API; when a signal is missing or stale the callout says
so instead of guessing.

### 6.3 Action rail
Ordered list: one primary (`--dikw-action`), then secondary
(`--bg-surface-subtle` + `--border-default`), then ghost. Destructive actions
are outlined in `--status-error`, never filled. Permission-denied actions are
shown disabled with the reason, not hidden, so the model stays legible.

### 6.4 Data table
Sticky header, compact rows for raw data, tabular numerals, right-aligned
numeric columns, row selection opens the detail below or in a drawer, status
pills, mono ids. Sorting and filtering are local until the API supports them.

### 6.5 Status pill
Mono label with a state dot: ok / warn / error / muted, coloured from the
status tokens with a 12–14 % background mix. Never uses the action accent.

### 6.6 Command palette
`⌘K` / `Ctrl+K` opens a centred dialog with grouped results: Navigate (with
`g w`, `g c`, `g d`, `g t`, `g a` hints), Datasets, Actions, Theme. Arrow keys
and `Enter` navigate; `Esc` closes; the active row uses the insight accent.
The palette is the only place that lists every theme.

### 6.7 States
- **Loading**: skeleton rows in tables, dimmed canvas, no layout shift.
- **Empty**: one sentence and one action ("No assets in this workspace yet —
  add one from the palette").
- **Error**: inline alert with the server message and a retry; never a toast
  for a failed load.
- **Read-only**: a muted badge plus disabled actions with reasons.
- **Success**: a single notice line, auto-dismissed, announced via a live
  region.

## 7. Screens

### 7.1 Workspace (author)
Context header for the selected asset, topology canvas with the dot grid and
asset nodes (name, kind chip, mono id, owner, one insight line), palette for
adding assets, and a compact "recent runs" table. Creation of projects and
workspaces moves out of the main flow into a dialog launched from the
switcher and the palette; the selector panel becomes a compact context
switcher in the top bar.

### 7.2 Catalog (trust)
Product list on the left (data), trust card in the centre with a four-cell
status matrix (trust, freshness, quality, health) as the information layer,
lineage and provenance fields, and the insight summary above. Actions:
record observation, open contract.

### 7.3 Deployments (operate)
DIKW rail for the lifecycle (`PLANNED → GATED → APPROVED → APPLIED`), compact
history table with row selection, selected plan with steps and gate verdict,
approvals list. Actions live in the rail: request plan (primary when nothing is
in flight), request apply, request rollback (danger outline); each request opens
a dialog that collects the rationale. An approval waiting on someone else shows
who and since when; decided approvals come from the audit trail (`DEC-CP-017`).

### 7.4 Tasks (operate)
Inbox list on the left, task detail with the fields the API returns, rationale
field, approve (primary) and reject (danger outline). The workflow API returns
runtime tasks only, so the "recent decisions" list is built from
`workflow.task.completed` audit events with decision, rationale and timestamp.

### 7.5 Access
Principal card, project profiles with permission chips (data layer), product
service principals table, audit tail. Registration and teardown are dialogs
behind rail actions.

### 7.6 Login
Card with the product statement, one primary action, issuer hint and the
theme menu, so the theme can be chosen before signing in.

## 8. Keyboard and accessibility

- `⌘K` / `Ctrl+K` palette; `g` then `w c d t a` for sections; `Esc` closes
  dialogs and the palette; `/` focuses search inside a table.
- Focus returns to the trigger when a dialog closes; the palette traps focus.
- Notices and errors use `role="status"` / `role="alert"`.
- Colour is never the only signal: pills carry text, the rail carries labels.
- Honour `prefers-reduced-motion` for the theme transition and the palette.
- Targets at least 32 px high; text contrast from the tokens. Coloured text on
  a tinted background uses a derived foreground mixed with the text token so
  that status, insight, data, action and muted text stay above 4.5:1 in all
  three themes; a test computes the contrast in the build (`DEC-CP-018`).
- `/` focuses the search field of a table; the palette and dialogs trap Tab.

## 9. Responsive rules

| Width | Shell |
| :--- | :--- |
| ≥ 1180 px | full shell (rail 216 / main / action rail 320) |
| 900–1180 px | nav collapses to icons, action rail 280 px |
| < 900 px | no side rail; the rail becomes a bottom sheet that keeps the primary action visible and a toggle for the insight and the other actions; tables scroll horizontally with a sticky first column |

## 10. Token and theme-layer migration

1. Rename tokens in `themes.css` and `styles.css` per §1.1; derive status
   backgrounds with `color-mix`; add the spacing, radius-pill, row-height and
   transition tokens; switch the canvas grid to `.canvas-dot-grid`.
2. Add the zero-flash inline script to `index.html`; keep `theme.ts` as the
   runtime API and align its names with `getTheme` / `setTheme`.
3. Decide C2 (dark first visit) and implement it in the inline script if kept.
4. Bundle `Geist Sans` (C5) and apply `--font-insight` only to insight text.
5. Update the token test to the new token names and add checks for the spacing
   scale and the `.canvas-dot-grid` rule.

## 11. Implementation plan

Each phase is D4-first (sidecar, docs, EWP, recompile) and test-first.

| Phase | Scope | Tests |
| :--- | :--- | :--- |
| P0 | token migration, zero-flash script, font and status decisions | token test, theme module tests, snapshot of the three themes |
| P1 | app shell: top bar, nav rail, action rail, context header, DIKW rail, palette | shell rendering, rail state, palette keyboard behaviour, rail component states |
| P2 | Workspace and Catalog views | node and canvas tests, table density, insight callout content rules |
| P3 | Deployments, Tasks, Access views | table selection, plan/gate states, approve/reject flow, read-only states |
| P4 | responsive rules, shortcuts, reduced motion, empty/loading/error polish | viewport tests, keyboard tests, accessibility checks |

## 12. Prototype and evidence

- `docs/planning/ux-prototype/index.html` — static prototype: app shell, five
  views, command palette, three themes, sample data from the reference e2e
  drill. Open it directly in a browser; `⌘K` / `Ctrl+K` opens the palette.
- Screenshots: `docs/planning/ux-prototype/*.jpg` (workspace in three themes,
  catalog, deployments, tasks, access, palette).

The prototype is a design artefact, not application code: it has no API
client, no authorization and no tests.

## 13. Open questions

1. C2 — dark first visit: follow the new guide (always Optical Prism unless
   stored) or keep the `prefers-color-scheme` fallback?
2. C1 — should the earlier theme specification be marked superseded or
   removed?
3. Should the prototype be kept in the repository or moved to a design
   review artefact?
4. Implementation order: shell first (P1) or views first?
