# Architecture Decisions — Alembic Control Plane

## DEC-CP-001 — Separate repository with its own D4 sidecar

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** The control plane has a different lifecycle, risk profile and UI
  stack from the existing data platform, while remaining tightly coupled to its
  runtime APIs.
- **Decision:** Implement the control plane in its own repository,
  `data-platform-control-plane`, with its own `SYS-CONTROL-PLANE` D4 sidecar.
  Model the existing platform as `EXT-DATA-PLATFORM` and the OIDC provider as
  `EXT-IDP`.
- **Consequences:** Independent versioning and governance; cross-system
  integration is explicit at the external boundary. Cross-repository D4
  registry/system-map can be added later if needed.
- **Traceability:** `SYS-CONTROL-PLANE`, `EXT-DATA-PLATFORM`, `EXT-IDP`.

## DEC-CP-002 — React and TypeScript canvas UI

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** The product requires a drag-and-drop workspace canvas, typed
  asset/link editing and deployment/audit views with RBAC-aware rendering.
- **Decision:** Build the canvas as a React + TypeScript SPA using a mature
  graph/canvas library (React Flow class), with an OpenAPI-typed API client.
- **Consequences:** Strong client-side typing and testability; UI remains a
  projection — authorization and validation are server-side only.

## DEC-CP-003 — Separate user and product service-principal identities

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Control-plane users design and approve changes; product system
  tasks must execute without impersonating humans or carrying human tokens.
- **Decision:** Human interaction uses the OIDC user identity. System tasks run
  as product-aligned service principals; a product may have more than one
  principal (e.g. deploy, runtime, serve). Audit records capture both
  `initiator` and `executed_as`.
- **Consequences:** Clear non-repudiation and least privilege; token/credential
  management is confined to backend services and never exposed to the browser.
- **Traceability:** `PER-BUILDER`, `PER-APPROVER`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-AUDIT`, `EXT-IDP`.

## DEC-CP-004 — OIDC security groups mapped to versioned project profiles

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Access must scale across many products and be manageable by
  enterprise identity groups without direct user-by-user edits.
- **Decision:** OIDC group/audience claims are mapped to versioned **project
  profiles** — collections of permissions. All access (user and service
  principal) flows through security-group/profile assignments enforced
  server-side.
- **Consequences:** Group membership is managed in the IdP; permission changes
  are reviewed mappings in the control plane; no client-side authorization.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-RBAC`.

## DEC-CP-005 — Logical isolation first, physical deployment targets later

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Logical project/workspace segregation satisfies the initial
  multi-product requirement, but products may later require separate runtimes
  (e.g. multiple Kubernetes clusters).
- **Decision:** Model workspaces with logical security segregation and include
  an environment/deployment-target abstraction from the beginning. Add
  physical runtime targets and isolation in Stage 7.
- **Consequences:** Early schema and API account for targets; no rewrite when
  physical isolation and multi-cluster scheduling arrive.
- **Traceability:** `CNT-API.CMP-CATALOG`, `CNT-DB.CMP-SCHEMA`.

## DEC-CP-006 — Database adapter first

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** The deployment engine needs a proving adapter for contracts,
  planning, idempotency, rollback, and service-principal execution.
- **Decision:** Implement the database asset adapter first, targeting Unity
  Catalog / Iceberg REST, before adding stream, logging, report, web interface,
  pipeline, component and agent-tool adapters.
- **Consequences:** Proves governed desired-state deployment on the platform's
  core asset type; additional adapters reuse the same execution contract.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER`.

## DEC-CP-007 — Governance, security and observability embedded from Stage 0

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** A privileged deployment control plane without contracts,
  policy, audit and identity foundations is enterprise risk.
- **Decision:** Establish D4 architecture, contracts, policy, agent profile,
  audit model and OTLP telemetry plan before building the canvas; all stages
  include explicit gates and evidence.
- **Consequences:** Slower initial UI progress, but every later feature lands on
  a governed, auditable and observable foundation.
- **Traceability:** `SYS-CONTROL-PLANE`, `CONTRACT-CONTROL-PLANE-ASSET`,
  `CONTRACT-CONTROL-PLANE-API`, `d4.policy.yaml`, `docs/planning/control-plane-plan.md`.

## DEC-CP-008 — Projects deployable from GitHub or similar Git providers

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Projects must be deployable from GitHub or a similar Git
  provider so definitions have review, history and reproducible commits.
- **Decision:** Represent every project as a declarative `Project` manifest
  (`contracts/project-manifest.schema.json`) stored in Git. The control plane
  connects to GitHub or a generic Git provider, receives signed webhooks or
  polls, imports manifests at a pinned commit SHA, validates contracts/policy
  and plans/applies through the normal approval path. Deployments and audit
  records retain repository, commit and manifest path provenance. Canvas edits
  can export a manifest and open a reviewable pull request through the
  configured provider connection; secrets stay outside manifests.
- **Consequences:** Git review can gate deployment inputs and rollback is
  reproducible by commit; requires a Git provider integration component
  (`CNT-API.CMP-GITSYNC`), webhook signature verification and secret-managed
  provider connections.
- **Traceability:** `EXT-GIT`, `SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC`,
  `REL-GIT-API-01`, `REL-API-GIT-01`,
  `CONTRACT-CONTROL-PLANE-PROJECT-MANIFEST`.

## DEC-CP-009 — Product trust contract, trust card and publish/deploy gates

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** The most common data-platform user complaint is not lacking
  features but not trusting the data: ownership, freshness, quality, lineage,
  health and change impact are unclear. A privileged asset control plane must
  make trust a product feature and a deployment gate from the start.
- **Decision:** Require every asset to satisfy
  `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST` (`contracts/product-trust.schema.json`)
  covering lifecycle/discoverability, data-quality checks and deployment gate,
  lineage/provenance, compatibility/deprecation policy, health/freshness
  observability and support. Expose a searchable product catalog and trust card
  (`CNT-API.CMP-TRUST`, `CNT-CANVAS.CMP-CATALOGVIEW`) with explicit
  fresh/stale/unknown and trust statuses; fail closed on missing or failing
  required gates before publish/deploy.
- **Consequences:** Users can judge whether a product is safe to use; stale or
  incomplete trust signals are visible rather than hidden; extra metadata and
  runtime observation work is required in Stages 2–4.
- **Traceability:** `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-TRUST`,
  `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW`,
  `REL-CANVAS-API-05`, `REL-API-API-06`, `REL-API-DB-05`,
  `REL-API-DATAPLATFORM-02`.

## DEC-CP-010 — Flowable Open Source 8.0.0 for approval/lifecycle workflows

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Deployment approvals, publishing, access requests, exceptions
  and asset lifecycle need human tasks, wait states, escalation, delegation,
  retries and auditable process state. Ad-hoc status columns in the API would
  duplicate a workflow engine; Camunda 8 production self-managed licensing is
  incompatible with the open-source reference stack; Temporal lacks a
  BPMN/human-task model; Dagster/Airflow are data orchestrators, not approval
  engines.
- **Decision:** Use Flowable Open Source 8.0.0 (Apache-2.0; BPMN 2.0, CMMN,
  DMN engines; PostgreSQL; JDK 17+/Spring Boot 4) as `CNT-WORKFLOW`.
  Process definitions are versioned in Git and deployed through the
  control-plane API. The API/deployer use Flowable REST and external tasks;
  the React/TS task inbox and workflow timeline go through the control-plane
  API; Flowable UI/IDM is not exposed. Process instances correlate to
  deployment/audit IDs and record process-definition version on approvals.
  Dagster remains the data-pipeline scheduler.
- **Consequences:** Real BPMN semantics and auditability with an Apache-2.0
  engine on existing PostgreSQL; adds a JVM/Spring service to operate, pin,
  back up and upgrade. A narrow adapter boundary isolates Flowable so the
  process engine can be upgraded or replaced without rewriting domain APIs.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-WORKFLOW`,
  `SYS-CONTROL-PLANE.CNT-WORKFLOW.CMP-ENGINE`,
  `REL-API-WORKFLOW-01`, `REL-WORKFLOW-DB-01`,
  `docs/planning/control-plane-plan.md` §2.2.

## DEC-CP-011 — Stage 2 substrate: versioned PostgreSQL schema, explicit trust signals and signed Git/Flowable boundaries

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Stage 2 must make projects, workspaces, assets, links, trust
  observations, Git provenance, deployments and workflow correlation durable
  without silently trusting unverified platform signals or exposing credentials
  to manifests/browsers.
- **Decision:** Use a versioned SQL-migration PostgreSQL schema with
  optimistic version columns, transactional manifest import and an append-only
  audit trigger. Trust cards derive `fresh`/`stale`/`unknown`,
  `passing`/`failing`/`unknown` and `healthy`/`degraded`/`unhealthy`/`unknown`
  explicitly from the latest timestamped snapshot and SLA; unknown/stale/failing
  required signals leave status `draft`/`untrusted` and block publish/deploy
  gates unless a declared `warn-only` quality gate permits observed quality
  failures. Git manifests are imported only at a pinned 40-character commit SHA
  after schema/graph/secret validation; webhooks require HMAC-SHA256 signatures
  and replay-safe delivery IDs and only enqueue commit-pinned syncs; canvas
  exports are validated manifests opened as provider pull requests. Flowable
  is accessed only through a narrow REST/external-worker adapter with
  Git-versioned BPMN definitions restricted to a validated subset; browser
  access is via control-plane API only, and engine outages mark required
  approval deployments failed without auto-approval.
- **Consequences:** Strong traceability, non-repudiation and fail-closed trust
  behaviour; more metadata and migration discipline to maintain. Live Flowable
  container verification, per-kind asset schemas, React inbox/canvas and real
  database deployment adapter remain later-stage work.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`, `CMP-TRUST`, `CMP-GITSYNC`,
  `SYS-CONTROL-PLANE.CNT-WORKFLOW.CMP-ENGINE`,
  `docs/domains/delivery/control-plane/security/threat-model.md`,
  `docs/domains/delivery/control-plane/operations/observability-audit-contract.md`,
  `docs/planning/control-plane-plan.md` Stage 2.

## DEC-CP-012 — Secrets through a provider-neutral platform keyvault broker (OpenBao first backend)

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** The control plane needs Git provider tokens, Flowable credentials
  and product service-principal client credentials without embedding a specific
  keyvault SDK, storing secrets in manifests/browser/logs or locking into one
  backend. The platform provides a keyvault capability with OpenBao as the first
  backend, fronted by a broker API/sidecar so the provider can be swapped.
- **Decision:** All secret access uses `secret://<path>` references resolved
  through the platform keyvault broker API (`POST /v1/secrets/resolve`) via the
  provider-neutral `HttpSecretBrokerClient` in `secret_broker/broker.py`.
  Callers authenticate with OIDC tokens and are constrained by broker
  allowlists and path prefixes; the broker authenticates callers and talks to
  OpenBao only through a swappable provider adapter. OpenBao is never exposed to
  control-plane applications directly. Local-development environment fallbacks
  are explicit placeholders only and must not hold production credentials.
  Secret values/broker tokens are never logged, persisted in audit or exported
  as telemetry attributes.
- **Consequences:** The backend (OpenBao, another keyvault or cloud secret
  manager) can be replaced behind the broker without client changes; the broker
  becomes a fail-closed runtime dependency with rotation/HA follow-ups in
  platform Stage 8 hardening. Cross-project traceability: `DEC-DP-030`,
  `REL-KEYVAULT-KEYVAULT-01`, `REL-KEYVAULT-IDP-01`,
  `REL-CONTROL-PLANE-KEYVAULT-01`.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC`,
  `docs/domains/delivery/control-plane/operations/observability-audit-contract.md`.

## DEC-CP-013 — React/TypeScript UI with OIDC PKCE, RBAC-aware rendering and API-only workflow access

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** Stage 5 delivers the workspace canvas, product catalog/trust cards,
  deployment preview/approvals, task inbox/workflow timeline and access view.
  The browser must never hold service-principal secrets or become an
  authorization authority, and Flowable UI/IDM must not be exposed directly.
- **Decision:** Build the UI as a React 18 + TypeScript + Vite SPA under
  `src/ui/` using `@xyflow/react` for the drag-and-drop workspace canvas.
  Human login uses OIDC Authorization Code + PKCE with a public client; tokens
  are kept in browser session storage/memory only and never include product
  service-principal credentials. All data/workflow operations call the
  control-plane API through a typed OpenAPI-aligned client; UI permission checks
  are UX projection only and the server remains authoritative. Task inbox and
  deployment timeline use `/api/v1/workflows/*` and `/api/v1/deployments/*` only.
  React escaping is used (no unsafe HTML injection), and semantic/accessible
  controls plus loading/error/empty states are mandatory.
- **Consequences:** Testable component/model suites (Vitest + Testing Library),
  clear separation from server enforcement, and no direct Flowable exposure.
  Browser XSS/token theft remains a residual risk mitigated by short-lived
  tokens, session storage/no service secrets and server-side authorization.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS`, `CMP-CANVAS`,
  `CMP-DEPLOYVIEW`, `CMP-ACCESSVIEW`, `CMP-CATALOGVIEW`, `CMP-APICLIENT`,
  `REL-CANVAS-IDP-01`, `REL-CANVAS-API-01..05`.

## DEC-CP-014 — CORS allowlist and server-side OIDC public-client token exchange for the browser UI

- **Status:** Accepted
- **Date:** 2026-12-19
- **Context:** The SPA is served on a loopback origin (reference
  `http://127.0.0.1:8101`) and calls the API on another origin
  (`http://127.0.0.1:8100`) with a bearer token. The platform Dex token
  endpoint does not emit browser CORS headers for `/token`, so a browser PKCE
  code exchange directly against Dex fails with a network error, and API
  preflight requests are rejected without CORS middleware.
- **Decision:** Add an explicit, configuration-driven API CORS allowlist
  (`CORS_ALLOWED_ORIGINS`; no wildcard origins, no cookies/credentials mode)
  for the reference UI origins and safe request/response headers. Provide a
  public, unauthenticated `POST /api/v1/auth/oidc/token` backchannel that
  accepts only `code`, `codeVerifier` and `redirectUri`, performs the
  authorization-code exchange as the public `control-plane` client against the
  configured Dex token endpoint server-side, returns only the minimal access
  token response, fails closed on IdP/validation errors and never audits,
  logs or stores the verifier or tokens. The SPA uses a configurable
  `tokenEndpoint` (defaulting to the API backchannel) while retaining direct
  endpoint support for tests/deployments where browser CORS is already
  available.
- **Consequences:** Browser PKCE login works without weakening token endpoint
  CORS or introducing client secrets; API calls succeed from explicitly
  allowlisted UI origins. The API becomes a thin backchannel for token
  exchange, so its availability/rate limiting and production TLS/CSP follow
  the API operational hardening.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT`,
  `REL-CANVAS-IDP-01`, `REL-CANVAS-API-04`, `CP-T-091`.

## DEC-CP-015 — Alembic design system: three end-user themes, token-only styling and earned colour

**Date:** 2026-12-19

**Context:** The canvas UI shipped with one hand-tuned light palette
(`--cp-*` custom properties in `styles.css`). The Alembic design-system
specification (`docs/planning/alembic-design-system-theme-specification.md`,
sections 1–4) defines the brand metaphor (Data → Information → Insight →
Action), three end-user switchable themes, the complete CSS token set and the
font loading rules. Sections 5 onward (layout hierarchy and DIKW signature
components) are not written yet.

**Decision:** Adopt the specification's token layer now:

- `src/ui/src/styles/themes.css` holds the three themes verbatim as CSS custom
  properties scoped to `data-theme` on `<html>` (`optical-prism` default,
  `mission-control`, `architectural-atelier`).
- The selection persists in `localStorage` under `alembic-theme` and falls back
  to `optical-prism`, or `mission-control` on a first visit when
  `prefers-color-scheme: dark` is set.
- Component styling consumes tokens only; no colour literals outside
  `themes.css`. "Earned colour" is enforced by mapping the DIKW accents: data
  layers stay muted and monospaced, structure uses borders, insight accents
  highlight insights, and the action accent is reserved for primary actions,
  alerts and CTAs.
- Numeric KPIs, timestamps and table columns use `font-variant-numeric:
  tabular-nums`.
- Layout and component rules wait for the missing sections; this decision covers
  the theme layer and the restyle of the existing views only.

**Consequences:** The UI gains a theme switch and a consistent token surface
that the remaining specification sections can build on. Tests assert the theme
module behaviour and that no colour literal lives outside `themes.css`. The
sidecar models the layer as `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME` with
`REL-CANVAS-THEME-01`.

**Amendment (2026-12-19, `CP-T-106`):** The revised specification
(`docs/planning/alembic-design-system-specification.md`) supersedes the earlier
theme specification and is authoritative. Conflicts resolved with the product
owner:

- No `prefers-color-scheme` fallback: the theme is `optical-prism` unless a
  theme is stored under `alembic-theme`. The zero-flash inline script in
  `index.html` applies it before stylesheets render.
- Status backgrounds are derived with `color-mix` from `--status-ok`,
  `--status-warn` and `--status-error`; no background tokens are added.
- `--font-insight` is reserved for insight text (serif in
  `architectural-atelier`); headings stay on `--font-sans`.
- `Geist Sans` is bundled for `mission-control`.
- The theme module exposes `ALEMBIC_THEMES`, `getTheme()` and `setTheme()` as
  the specification names them.

## DEC-CP-016 — DIKW application shell, command palette and contextual action rail

**Date:** 2026-12-19

**Context:** The canvas UI is a single page with top tabs, an always-visible
selector panel and inline creation forms. The UX design
(`docs/planning/alembic-ux-design.md`) requires the DIKW layout: quiet data,
bordered information, elevated insight and one decisive action per context,
plus keyboard-first navigation.

**Decision:**

- The application shell (`SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL`) owns the top
  bar (brand, breadcrumbs, project/workspace switchers, palette trigger,
  environment, task bell, identity), the left navigation rail grouped
  Author / Operate, the main region and the contextual action rail.
- The action rail carries the insight callout, the actions for the current
  context and a few facts. Exactly one action is primary; permission-denied
  actions stay visible but disabled with the reason.
- The 4-stage distillation rail (`RAW → CURATED → DERIVED → ACTIONED`) is
  derived from data the API already returns; a stage with no signal renders as
  pending, never as complete. For deployments the rail maps to
  `PLANNED → GATED → APPROVED → APPLIED`.
- Insight text is generated from trust and deployment facts; missing or stale
  signals are stated, never guessed, and no confidence value is invented.
- Project, workspace, asset, principal and teardown forms move into dialogs.
- `Cmd+K` / `Ctrl+K` opens the command palette (navigation, datasets, actions,
  themes); `g` then `w c d t a` jumps between sections.

**Consequences:** Views become components inside the shell; the existing
API client, authorization model and server-side enforcement are unchanged. The
UI stays a projection: the rail shows what the API permits.


## DEC-CP-017 — Operate views: deployment lifecycle, task decisions and access dialogs

**Date:** 2026-12-19

**Context:** The Deployments, Tasks and Access sections still use the Stage 1
panels: a deployment list with inline rationale input and request buttons, a
task inbox that renders every task as a full form, and an access panel with an
inline principal-registration form and a two-step delete. The UX design
(`docs/planning/alembic-ux-design.md` §7.3–7.5) asks for a lifecycle rail, a
compact history table with row selection, a task inbox with a detail pane and a
recent-decisions list, and dialogs for registration and teardown. The workflow
API returns runtime tasks only (`list_tasks` never returns completed tasks), and
there is no approvals endpoint: decisions are recorded as audit events with the
rationale and the deployment id in the event metadata.

**Decision:**

- `DeploymentsView` shows the selected deployment in the context header with the
  `PLANNED → GATED → APPROVED → APPLIED` rail, a compact history table with row
  selection, the plan with its steps and gate verdict, and the approvals:
  waiting approvals come from open workflow tasks (who and since when), decided
  approvals from audit events whose metadata names the deployment. Principals
  without `audit.read` see the waiting approvals and a statement that decision
  history needs that permission.
- Deployment requests stay in the action rail; each request opens a dialog that
  collects the rationale, so no rationale field sits in the reading path.
  `Request plan` is primary when nothing is in flight; while a deployment is
  awaiting approval the primary action is `Review approval`. Requests are
  disabled with a reason when a deployment is in flight or the permission is
  missing.
- `TasksView` shows the inbox on the left, the selected task with the fields the
  API returns and the approve (primary) / reject (danger) decision form, and a
  recent-decisions list built from `workflow.task.completed` audit events with
  decision, rationale, initiator and timestamp. Nothing is invented for
  completed tasks.
- `AccessView` shows the principal card, project profiles with permission
  chips, the product service-principal table and the audit tail. Registration
  and teardown are rail actions that open dialogs.
- The superseded `DeploymentPreview`, `TaskInbox` and `AccessView` components
  are removed once the views cover their behaviour; their tests move with the
  behaviour.

**Consequences:** The operate sections read as projections of API facts. The UI
type for audit events gains the optional `metadata` object the API already
returns; no API or authorization change is needed.

## DEC-CP-018 — Responsive shell, keyboard polish and AA contrast for coloured text

**Date:** 2026-12-19

**Context:** The shell was built for wide screens only: under 900 px the action
rail was hidden, which removed the actions and the insight, and the collapsed
navigation lost its labels from the accessibility tree. The design asks for
skeleton loading rows, an auto-dismissed success notice, a `/` shortcut for
table search, focus traps and reduced motion. A contrast check of the three
themes found that the specification tokens, used as text on their own tinted
backgrounds, fall below 4.5:1 in the default theme (status pills 2.8–4.0:1,
primary button 3.6:1, insight on its background 3.6:1) and that muted text is
3.7:1 in the dark theme.

**Decision:**

- Under 900 px the action rail becomes a bottom sheet driven by `matchMedia`,
  with the primary action always visible and a toggle for the insight and the
  remaining actions. There is one rail instance in the DOM. Tables scroll
  horizontally with a sticky first column, and the collapsed navigation shows a
  glyph with an `aria-label` and a title.
- `/` focuses the search field of a table view when focus is not in a control.
  The palette and the dialogs keep Tab inside; dialogs return focus to the
  trigger.
- Loading uses skeleton rows with a visually hidden status text, so there is no
  layout shift; the success notice is announced in a live region and dismissed
  after six seconds.
- `prefers-reduced-motion` disables transitions and animations for the theme
  switch, overlays, the rail and the canvas.
- The specification tokens stay verbatim. Text that sits on a tinted background
  uses a derived foreground mixed with the text token
  (`--status-*-text`, `--dikw-data-text`, `--dikw-insight-text`,
  `--dikw-action-text`, `--text-muted-aa`), the primary button uses an 80 %
  action mix, and a test computes the WCAG contrast of every pair in all three
  themes.

**Consequences:** The default theme keeps its hue but reads darker on pills,
the active navigation item and the primary button. No token in
`themes.css` changes, so the design-system specification remains the source for
the palette.

## DEC-CP-019 — Plan-bound approvals, scoped task authorization and workflow history APIs

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Apply/rollback approval tasks were created before the
  deterministic plan and gate result existed, so approvers could not review the
  plan hash they authorized; apply re-planned after approval without binding the
  approval to the reviewed state. Self-approval was only caught in the deployer
  policy, task visibility was global by profile, and completed-task history lived
  only in the bounded audit window. The shared Docker image healthcheck also
  marked the deployer worker unhealthy and CI omitted UI/build/compose checks.
- **Decision:** For apply/rollback requests the deployer plans first, persists
  the plan and starts the Flowable human task with `planHash`, summary and gate
  result in variables and workflow-instance metadata. Task completion records
  the plan hash on the approval, requires rationales, enforces separation of
  duties and project/workspace/candidate-profile access, and supports
  claim/unclaim. Apply re-plans and fails closed if the plan hash changed or the
  approval does not bind to it. Approvals and workflow instances are exposed via
  RBAC-protected history APIs; local workflow-instance status is updated through
  decisions and external tasks. Migration 0003 adds deployment initiator/
  executed-as kinds and approval plan hash. The shared image healthcheck is
  removed (API/UI keep explicit healthchecks) and CI runs UI tests/build and
  compose config validation.
- **Consequences:** Approvers authorize a concrete, reproducible plan and stale
  approvals cannot deploy drifted state. Task actions become project-scoped and
  auditable; completed approvals remain queryable. Apply requests now return
  queued/planning while the worker prepares the plan and approval task; clients
  wait for `awaiting_approval` or use the workflow/approvals APIs. Flowable and
  local metadata still require reconciliation hardening in a follow-up.
- **Traceability:** `CP-T-120`, `EWP-CONTROL-PLANE-15`,
  `CNT-API.CMP-DEPLOYAPI`, `CNT-WORKFLOW.CMP-ENGINE`,
  `CNT-DEPLOYER.CMP-APPLY`, `REL-API-WORKFLOW-01`.

## DEC-CP-020 — Stream asset adapter over Kafka Admin Protocol and Apicurio Registry

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Stage 6 expands governed deployments beyond database assets.
  Stream assets already have a strict kind contract (`stream.schema.json`) and
  the reference platform provides Kafka 3.9 and Apicurio Registry 2.6, but the
  planner, engine and worker only dispatch the Unity Catalog database adapter.
- **Decision:** Add a stream adapter that provisions Kafka topics (partitions,
  `retention.ms`, `cleanup.policy`) and registers JSON schemas in Apicurio with
  a compatibility rule and governance metadata labels derived from the asset
  contract. Use a narrow Kafka admin boundary (`KafkaPythonAdmin` over
  kafka-python) plus Apicurio REST with fail-closed error mapping. Extend the
  planner with deterministic stream desired state (parsing retention strings
  such as `7 days`, defaulting schema subject to `<topic>-value`, defaulting
  payload schema to a governed draft-07 envelope when
  `configuration.schema` is absent, and requiring draft-07 `$schema` on custom
  schemas because Apicurio 2.6 compatibility checks use the draft-07 checker),
  and dispatch observations/convergences per asset kind through an adapter map
  in the deployment engine. Rollback restores prior topic/schema state or
  deletes created resources; rollback actions carry the product service
  principal identity and audit metadata. Local reference Kafka/Apicurio remain
  loopback/no-auth; production credentials stay in the secret store/broker.
- **Consequences:** Mixed database and stream workspaces plan and apply through
  the same deterministic plan/approval flow; unsupported kinds still fail
  closed. Kafka topic partition shrinkage is rejected explicitly rather than
  silently ignored. Topic/schema ACL management and SASL/OIDC client wiring are
  follow-ups.
- **Traceability:** `CP-T-121`, `EWP-CONTROL-PLANE-16`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-STREAMADAPTER`,
  `REL-DEPLOYER-DATAPLATFORM-03`, `REL-DEPLOYER-DEPLOYER-04`.

## DEC-CP-021 — Logging sink adapter over telemetry Kafka topics and Grafana dashboards

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Stage 6.2 extends governed deployments to logging assets. The
  logging contract declares a dataset, retention, optional redaction policy,
  classification filter and alert route. The reference platform routes OTLP
  logs/audit to `telemetry.live.*` Kafka topics, lands `obs.*` observability
  tables and exposes Grafana dashboards through its HTTP API. The control
  plane cannot safely rewrite read-only collector config files at runtime.
- **Decision:** Add a logging sink adapter that maps `dataset` values of the
  form `platform.<signal>` to the platform telemetry topic
  `telemetry.live.<signal>` and observability table `obs.<signal>`, ensures the
  topic exists with the declared retention and `cleanup: delete` policy, and
  manages a deterministic Grafana dashboard (stable UID derived from dataset,
  governance tags, text panel describing dataset/topic/table/retention/
  redaction/classification filter/alert route/owner/contract/service principal)
  in the configured Grafana folder (`Platform` by default). Grafana credentials
  come from environment/secret-broker references only and are never logged.
  Planner emits deterministic desired state; adapter observes/creates/updates
  topics and dashboards idempotently, rejects malformed datasets/filters, and
  rollback restores prior topic configuration or deletes created resources and
  restores/deletes the dashboard. Collector config-file reload, Grafana alert
  rule provisioning and platform table DDL remain platform-managed follow-ups.
- **Consequences:** Logging assets become plan/approval/apply/rollback governed
  with observable Grafana metadata and telemetry-topic retention. Existing
  telemetry topics can be updated only through the normal plan-bound approval
  flow and rollback restores their prior settings.
- **Traceability:** `CP-T-122`, `EWP-CONTROL-PLANE-17`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-LOGGINGADAPTER`,
  `REL-DEPLOYER-DATAPLATFORM-04`, `REL-DEPLOYER-DEPLOYER-05`.

## DEC-CP-022 — Report adapter over Grafana dashboards and Metabase questions

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Stage 6.3 adds governed reports. The report contract declares a
  semantic model, refresh schedule, optional format (`dashboard`, `question`,
  `export`) and audience. The reference platform exposes Grafana dashboards and
  Metabase saved questions through HTTP APIs; Metabase connects to Cube's SQL
  API for semantic queries.
- **Decision:** Add a report adapter where `format=dashboard|export` manages a
  deterministic Grafana dashboard in the configured folder (`Platform`) with a
  governance text panel and tags, and `format=question` manages a Metabase
  saved question in the `Cube semantic layer` database using a required native
  `configuration.query`. Desired report state is deterministic and
  plan/approval-bound; adapter credentials come from environment/secret-broker
  references only, are obtained via Grafana Basic/Bearer headers or a Metabase
  session header, and are never logged/audited. Observe/converge are idempotent
  and rollback restores prior content or deletes/restores resources. Switching
  report format deletes the old resource type before creating the new one.
- **Consequences:** Reports become governed through the same plan/approval/apply
  and rollback lifecycle, with report metadata visible in Grafana/Metabase.
  Metabase collections/schedules and Cube model validation remain follow-ups;
  local Metabase/Grafana credentials are loopback placeholders only.
- **Traceability:** `CP-T-123`, `EWP-CONTROL-PLANE-18`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-REPORTADAPTER`,
  `REL-DEPLOYER-DATAPLATFORM-05`, `REL-DEPLOYER-DEPLOYER-06`.

## DEC-CP-023 — Remaining Stage 6 adapters: Supabase Storage manifests, Dagster validation and Portainer containers

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Stage 6 closes with web_interface, pipeline, component and
  agent_tool adapters. The reference platform provides Supabase Storage,
  Dagster GraphQL and Portainer with Docker socket access. The control plane
  must keep plan/apply/rollback, product service-principal attribution, trust
  gates and audit/telemetry consistent.
- **Decision:** Implement four adapters: (1) web_interface manages a
  deterministic private/public Supabase Storage bucket with a governance
  manifest containing route/authProfile/framework/sourcePath; (2) pipeline
  validates the target Dagster job exists through GraphQL and stores the
  governed pipeline manifest (orchestrator/job/schedule/engine/inputs/outputs)
  in platform storage; (3) component manages one or more Docker containers
  through the Portainer API with selected image, command, replicas and
  governance labels, replacing/restarting on drift and deleting on rollback;
  (4) agent_tool stores a private read-only allow-listed tool contract
  (toolName/readOnly/maxRows/timeoutSeconds/allowedTables) in platform storage.
  Supabase service-role/anon keys and Portainer credentials come from
  environment/secret-broker references only and are never logged; failures
  fail closed with redacted errors. Dynamic Dagster schedule materialization
  from pipeline manifests and runtime tool-registry consumption remain
  follow-ups while the governed manifests/contracts and validated Dagster
  job binding are active.
- **Consequences:** Every asset kind in the sidecar now has a governed
  plan/approval/apply/rollback adapter. Container deployments require images
  already available to the Portainer endpoint; storage manifests are versioned
  by content and rollback restores previous public flags/objects or deletes
  created buckets.
- **Traceability:** `CP-T-124` to `CP-T-127`, `EWP-CONTROL-PLANE-19`,
  `CNT-DEPLOYER.CMP-WEBADAPTER`, `CMP-PIPELINEADAPTER`,
  `CMP-COMPONENTADAPTER`, `CMP-AGENTTOOLADAPTER`,
  `REL-DEPLOYER-DATAPLATFORM-06` to `-09`.

## DEC-CP-024 — Deployment targets, physical isolation hooks and cross-workspace link approvals

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Stage 7 requires formal deployment targets beyond logical
  workspaces, capability/region/health metadata, quotas/network policy hooks,
  explicit cross-workspace link approval with classification checks, and
  multi-runtime target validation.
- **Decision:** Extend `deployment_targets` (migration 0004) with kind
  (`logical|compose|kubernetes|managed`), region, capabilities, credentials
  reference (secret store references only), health status/checked timestamp,
  quotas (`maxAssets`), network policy hooks, optimistic version and updated
  timestamp. Expose admin-managed target CRUD, target smoke validation
  (`logical` healthy; `compose` through Portainer; `kubernetes|managed` via a
  declared HTTP `healthUrl`), and workspace target pin/move APIs. The deployment
  engine resolves the workspace target, fails closed when a physical target is
  not healthy or lacks the asset-kind capability, enforces `maxAssets` quotas,
  and includes target identity in the deterministic plan hash and audit
  metadata. Cross-workspace links require an approved request (requester !=
  approver, rationale required) and a declared data classification at least as
  strict as both endpoint assets; same-workspace links keep existing behavior.
- **Consequences:** Logical workspaces remain the default; physical targets can
  be registered and smoke-validated before pinning. Cross-workspace data flows
  are explicit and auditable. Actual Kubernetes namespace/network-policy
  provisioning and backup/restore/chaos drills remain Stage 8/operational
  follow-ups; the target contract and enforcement hooks are active.
- **Traceability:** `CP-T-070`, `EWP-CONTROL-PLANE-20`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-TARGETS`, `REL-API-DB-06`.

## DEC-CP-025 — Operational hardening, readiness probes, recovery drills and break-glass audit

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Stage 8 requires an operable service under failure: readiness
  visibility for critical dependencies, SLOs and alert rules, backup/restore
  verification, failure/chaos drills, zero-downtime secret rotation and an
  audited break-glass procedure without weakening OIDC/RBAC or leaking secrets.
- **Decision:** Add public `GET /ready` dependency checks for PostgreSQL,
  Flowable and OIDC/JWKS (fail closed with 503 when any critical dependency is
  unhealthy); versioned SLO/alert configuration (`config/operations/operations.yaml`)
  validated against `CONTRACT-CONTROL-PLANE-OPERATIONS` and exposed with owner
  metadata through `GET /api/v1/operations/status`; migration 0005
  `operational_actions` and `worker_heartbeats`; deployer worker heartbeats;
  audited `operations.*` APIs for break-glass activation/closure, secret/key
  rotation records and backup/restore/chaos drill evidence with inline-secret
  rejection; dual-secret Git webhook verification (`GIT_WEBHOOK_SECRET_PREVIOUS`)
  for zero-downtime rotation; and backup/restore tooling plus a live drill
  covering backup/restore verification and Flowable outage fail-closed/recovery.
- **Consequences:** Break-glass is an audited, time-bounded operational record
  and does not bypass identity, RBAC or approval controls; emergency identity
  recovery still uses the IdP break-glass group. Backup dumps contain metadata
  and must be encrypted and access-controlled in production; local drills use
  temporary files and drop scratch databases. Kubernetes/network-policy
  execution, WORM retention and production secret-manager rotation remain
  infrastructure follow-ups documented in runbooks.
- **Traceability:** `CP-T-080`, `EWP-CONTROL-PLANE-21`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-OPS`, `REL-API-DB-07`, `REL-API-API-07`.

## DEC-CP-026 — Git proposal client and UI-managed promotion through the platform Deployment API

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Phase E (`DEC-DP-031`/`DEC-DP-032`) makes project repositories
  and CI pipelines external and establishes the platform Deployment API with
  the shared deployment engine. The control plane must stop acting as project
  deployment operator for new delivery flows while providing real Git proposal
  and UI-managed promotion workflows.
- **Decision:** Add project `deliveryMode` (`git-managed|ui-managed`), repository
  binding, Forgejo/Gitea provider support with real branch/commit/PR operations
  and base-commit optimistic concurrency, and a proposal API/UI with
  PR/commit/pipeline-status and manifest drift display. For `git-managed`
  projects the control plane only proposes changes and displays status; project
  deployment runs in the project pipeline and calls the platform Deployment API
  with project contract/config and provenance. For `ui-managed` projects the
  control plane stores immutable versions, computes promotion diffs, requires
  separation-of-duties approval, and submits `apply`/`rollback` promotions to the
  platform Deployment API (including storing the immutable version there) using
  the `svc-control-plane` service principal. The control plane records
  governance/approval state and never executes project deployment for these
  flows; the legacy workspace deployment endpoint remains for pre-Phase-E
  compatibility and is not used by Git/UI-managed project promotion.
- **Consequences:** One deployment engine runs in the platform; the control
  plane is a Git client, governance UI and approval recorder. Git provider
  tokens and deployment client secrets come from environment/secret references
  only and are never exposed to the browser or logs.
- **Traceability:** `DP-T-013`, `EWP-CONTROL-PLANE-22`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-GITPROPOSALS`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-PROMOTION`,
  `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-PROMOTIONVIEW`,
  `REL-API-FORGE-01`, `REL-API-DATAPLATFORM-03`.

## DEC-CP-027 — Domain-aligned control-plane package and documentation layout

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** The control-plane source packages were grouped mostly by technical
  layer and hand-written docs sat in flat `operations/`, `security/` and
  `standards/` folders. The platform documentation site now organizes content by
  logical platform domain and publishes the control-plane architecture centrally.
- **Decision:** Reorganize `src/control_plane/` into bounded-context packages:
  `core`, `interfaces/api`, `identity`, `governance/{contracts,trust,workflow}`,
  `delivery/{deployer,git,platform}`, `persistence`, `observability`, `operations`
  and `secrets`. Keep `src/ui/` as the UI application. Move hand-written docs into
  `docs/domains/delivery/control-plane/` (index, architecture, operations, security,
  standards) while keeping D4 generated architecture paths deterministic and
  planning/evidence/decisions at their governance-tooling paths. Publish a generated
  snapshot of the architecture and selected docs into the data-platform site with
  provenance and drift checking.
- **Consequences:** Imports, package discovery/entrypoints, Docker/Compose commands,
  scripts, tests, D4 annotations and documentation links change together with no
  compatibility shim. The control plane is visibly one bounded context in the central
  Delivery & Deployment domain; behavior and APIs remain unchanged.
- **Traceability:** `CP-T-141`, `EWP-CONTROL-PLANE-23`, `SYS-CONTROL-PLANE`.

## DEC-CP-028 — Alembic platform logo in the control-plane UI

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** The canonical `alembic-logo.png` was added under `docs/` and the
  platform docs/portal now share it. The control-plane top bar still rendered a
  CSS gradient brand mark instead of the platform asset.
- **Decision:** Track `docs/alembic-logo.png` in the repository, mirror it to
  `src/ui/public/alembic-logo.png` and use it for the control-plane top-bar
  brand image and favicon. Keep the logo asset vendored (no runtime CDN) and
  keep text brand labels accessible.
- **Consequences:** Branding is consistent across docs, portal and control
  plane; the brand mark is an image asset that needs no CSS gradient fallback.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL`, `DP-T-016`.

## DEC-CP-029 — Stable hook order across OIDC login/logout transitions

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** The Zava acceptance exercise found a P0 blank-page crash
  (`React #310`: rendered more hooks than during the previous render) after
  the OIDC callback completed login. `App` returned the `LoginScreen` before
  seven Git/promotion `useCallback` hooks, so the logged-out → authenticated
  render called more hooks than the first render. The logout transition had
  the inverse problem. The running UI container was also stale relative to the
  current build.
- **Decision:** Keep all hooks above the authenticated/logged-out early return
  (the Git/promotion callbacks now sit with the other hooks), add a red-first
  Vitest regression test mounting the OIDC callback path and asserting the
  authenticated shell renders without a hook-order error, rebuild/redeploy the
  control-plane stack, and verify with Zava Playwright Test 01.
- **Consequences:** Login and logout can transition in either direction
  without changing the hook count; future hooks must remain above the early
  return. Rebuild/redeploy is required when UI source changes so the running
  container cannot serve stale bundles.
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL`, `CP-T-144`,
  `EWP-CONTROL-PLANE-25`.


## DEC-CP-030 — Zava acceptance feedback: authoring metadata, source connectivity, ingestion runs and usability fixes

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** The Zava acceptance exercise reported eight open defects after
  the P0 login fix (`from-zava/004`–`011`): project description missing and
  project profile semantics unexplained/uneditable; asset dialog missing
  metadata/contract/trust controls, kind-specific configuration and edit path;
  canvas link creation sending server-managed fields (HTTP 422); no governed
  source connectivity; no ingestion trigger capability; stale task inbox; and
  builder sessions fetching forbidden deployments (HTTP 403).
- **Decision:**
  - Add project description plus `PUT /api/v1/projects/{projectId}` for
    description/profile edits, document the profile access rule in the dialog
    and warn for restrictive profiles while keeping `viewer` as default.
  - Extend the asset contract with optional `layer` (migration 0007), expose
    all metadata/contract/trust fields and kind-specific configuration in a
    shared create/edit form, add an Edit asset rail action, strip server-managed
    fields from all asset PUT payloads (including canvas links), and render
    layer/source/quality declarations on asset details and trust cards.
  - Add governed `source_connections` metadata (migration 0007): host/database/
    schema/username plus `secret://` reference only; validation and table
    discovery resolve through the KeyVault broker, persist `validated`/`failed`
    status + discovered tables, fail closed with redacted errors, and audit
    registration/validation/discovery. Restrict kind-configuration `*_ref`
    values to `secret://` references.
  - Add governed pipeline ingestion records and `POST .../ingestion-runs`
    triggers through Dagster GraphQL (`launchRun`) with rationale, initiator,
    status and redacted errors, plus UI trigger dialog and run history while the
    pipeline asset form exposes orchestrator/job/schedule/engine/inputs/outputs.
  - Auto-refresh the approver task inbox on interval/focus/visibility with a
    visible refreshing state, and gate deployment fetches on `deployment.read`
    so builder sessions produce no expected 403 console noise.
  - Release as **v1.2.4**, rebuild/redeploy the control-plane stack and re-run
    Zava UI acceptance tests against the live containers.
- **Consequences:** Source credentials remain outside metadata/browser/audit;
  validation fails closed when the broker or secret is unavailable. Pipeline
  ingestion triggers require Dagster GraphQL connectivity and an API service
  account allowed to launch the configured job; run polling to final Dagster
  state remains a follow-up. Asset layer is optional for backward compatibility
  and single-table database assets remain the supported namespace mapping.
- **Traceability:** `CP-T-145`, `CP-T-146`, `CP-T-147`, `CP-T-148`,
  `CP-T-149`, `EWP-CONTROL-PLANE-26`, `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`,
  `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL`,
  `SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA`.


## DEC-CP-031 — OIDC-authenticated KeyVault broker calls from the control plane

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Zava feedback `from-zava/012` found source-connection validation
  always returning 503: `HttpSecretBrokerClient` was constructed without a
  bearer token, so the platform KeyVault broker rejected calls with 401 even
  when the `secret://` value was seeded and the source was reachable.
- **Decision:** Add `OidcClientCredentialsTokenSource` to the provider-neutral
  secret broker boundary: it obtains and caches an OIDC client-credentials
  token from the configured Dex token URL (using `svc-control-plane`
  credentials), passes `auth_token` to `HttpSecretBrokerClient`, and never
  includes tokens/client secrets in errors or repr. Wire it for both the API
  and deployer secret broker clients, expose the existing platform deployment
  client credentials to the deployer compose service, and distinguish
  broker-auth unavailability from missing-secret validation failures in the
  redacted source-connection `lastError`/API code.
- **Consequences:** Source validation/discovery authenticate through the
  KeyVault broker allowlist (`svc-control-plane` / control-plane-deployers) and
  fail closed without leaking secrets or tokens. Production deployments can
  substitute a dedicated broker client/secret through existing settings.
- **Traceability:** `CP-T-150`, `EWP-CONTROL-PLANE-27`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER`, `DEC-CP-030`.


## DEC-CP-032 — Governed Silver/Gold transformation trigger and UI

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Zava feedback `from-zava/015` found no Silver/Gold transformation
  jobs or trigger UI after Bronze ingestion was delivered, blocking
  transformations, Gold reporting and end-to-end validation.
- **Decision:** Add workspace transformation runs (`migration 0008`
  `transformation_runs`): `GET/POST /api/v1/workspaces/{workspaceId}/transformations`
  validates target `silver|gold`, maps it to the configured platform-owned
  Dagster job (`zava_silver_transformation`/`zava_gold_transformation`), launches
  it through the existing Dagster GraphQL runner with rationale/initiator and
  records durable triggered/failed history with redacted errors and audit. Add
  the Workspace **Transformations** dialog (Silver/Gold buttons, rationale,
  recent run history). Transformation code remains platform-owned/versioned;
  the control plane only configures/triggers registered jobs and does not
  execute arbitrary SQL.
- **Consequences:** Silver/Gold transformations are triggerable/audited from
  the canvas and their tables/DQ results become available in Unity Catalog.
  New transformations require platform job/registry changes.
- **Traceability:** `CP-T-151`, `EWP-CONTROL-PLANE-28`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`,
  `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `DEC-CP-030`, `DEC-DP-036`.


## DEC-CP-033 — Governed report definitions: dataset binding, visuals, filters and query preview

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Zava feedback `from-zava/017` (ZAVA-DEF-013) found the report
  asset dialog only exposed metadata (`semanticModel`, `refreshSchedule`,
  `format`, `audience`, `query`). Dashboard/export desired state always emitted
  one static Grafana text panel and ignored query; question reports needed a
  free-form native query and no governed dataset/metric/dimension/filter model
  or query preview existed. Test 12 could not define the three Zava reports
  consuming Gold.
- **Decision:** Extend the report contract/UI with optional governed
  `dataset`, `metrics`, `dimensions`, `filters` and `panels` definitions.
  Validate that report datasets never reference Bronze/Silver tables, validate
  metric/dimension identifiers and filter safety, and render deterministic
  Grafana data panels (Postgres/Cube SQL datasource `cube-sql`, panel queries
  derived from semantic model metrics/dimensions, templated filters, refresh
  mapping) alongside the governance panel, or Metabase saved questions with
  generated/validated native SQL for question format. Add
  `POST /api/v1/workspaces/{workspaceId}/reports/validate` returning the
  normalized definition and query preview without executing or persisting
  anything, backed by the same planner validation used at deploy time.
- **Consequences:** Report assets can define real dashboards/visuals/filters
  over governed Gold datasets and preview queries before deployment. The
  control plane still never executes arbitrary user SQL: identifiers and filter
  expressions are validated, datasets are Gold-only, and queries are
  parameterized into the approved Cube SQL contract. Existing metadata-only
  report definitions remain backward-compatible.
- **Traceability:** `CP-T-152`, `EWP-CONTROL-PLANE-29`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-CONTRACTS`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER`,
  `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-REPORTADAPTER`,
  `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `DEC-CP-022`, `DEC-DP-037`.


## DEC-CP-034 — Reconcile ingestion and transformation run status with Dagster

- **Status:** Accepted
- **Date:** 2026-12-20
- **Context:** Zava ack `from-zava/018` reiterated that API run history for
  ingestion and transformation triggers remained `triggered` even after the
  corresponding Dagster runs succeeded. The Dagster run ids were stored and
  authoritative, but users/API clients had to query Dagster separately to know
  the final outcome.
- **Decision:** Add a bounded Dagster `runOrError` status lookup to the existing
  runner and reconcile `triggered`/`running` ingestion and transformation run
  records when listing run history. Extend migration 0009 run status enums to
  `triggered|running|success|failed`, map Dagster statuses
  (`SUCCESS`->`success`, `FAILURE`/`CANCELED`->`failed`,
  `STARTED`/`STARTING`/`CANCELING`->`running`, queued/not-started->`triggered`),
  persist transitions with version increments, and keep reconciliation
  fail-open for reads with redacted error text (`Dagster run failed`). List
  endpoints remain authorized with `asset.read`; Dagster credentials/query
  details are never exposed.
- **Consequences:** API/UI run histories converge to final Dagster outcomes
  without changing trigger semantics. If Dagster is temporarily unavailable,
  listing still succeeds and leaves the last known status; a later read
  reconciles once Dagster is reachable.
- **Traceability:** `CP-T-153`, `EWP-CONTROL-PLANE-30`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`,
  `SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA`, `DEC-CP-030`, `DEC-CP-032`.


## DEC-CP-035 — Git provider credential references in binding and provider resolution

- **Status:** Accepted
- **Date:** 2026-12-21
- **Context:** Zava feedback `from-zava/021` (ZAVA-DEF-014) found Git-integrated
  proposals returned 503 `secret_unavailable` until the Forgejo token was
  manually seeded at OpenBao `control-plane/git/forgejo/token`. The API already
  accepted optional `credentialsRef` on repository binding, but the UI had no
  field and `HttpGitProviderClient` always resolved the default broker path,
  ignoring the configured reference.
- **Decision:** Expose `credentialsRef` in project repository binding responses
  and the Git & Promote UI (default `secret://control-plane/git/forgejo/token`,
  editable). Store the reference only (never token values) with the Git
  connection and project source. Pass the binding's `credentialsRef` through
  proposal, drift, canvas-PR and status operations to the provider client;
  resolve that exact reference through the authenticated KeyVault broker. Reject
  unsafe references at the API and fail closed with `secret_unavailable` when a
  configured reference cannot be resolved or no broker is configured. Local
  bootstrap (`control-plane-up.sh` and platform git-provider secret init) seeds
  the Forgejo provider token into OpenBao from environment configuration.
- **Consequences:** An operator can bind a repository with an explicit provider
  credential reference and local setup seeds the documented path without manual
  OpenBao commands. Tokens remain backend-only and redacted; explicit references
  fail closed rather than falling back to an unmanaged credential.
- **Traceability:** `CP-T-154`, `EWP-CONTROL-PLANE-31`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC`,
  `SYS-CONTROL-PLANE.CNT-API.CMP-GITPROPOSALS`,
  `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `DEC-CP-026`, `DEC-DP-038`.
