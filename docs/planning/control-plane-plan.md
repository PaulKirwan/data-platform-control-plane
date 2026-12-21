# Plan: Alembic Control Plane — Multi-Product Asset and Deployment Control Plane

**Related:** [Architecture overview](../domains/delivery/control-plane/architecture/overview.md) · [Architecture index](../domains/delivery/control-plane/architecture/index.md) · [Decisions](../decisions.md) · [Generated tickets](tickets.md) · [`system.arch.yaml`](../../system.arch.yaml)

**Plan ID:** PLAN-CONTROL-PLANE-01
**Status:** complete for v1.2.0 (Stages 0–8 delivered in v1.0.0; Phase E Git proposal client and UI-managed promotion delivered under `DP-T-013` / `DEC-CP-026` / `EWP-CONTROL-PLANE-22` while the platform owns the shared deployment engine)
**Author:** data-platform-team
**Date:** 2026-12-19
**Traceability:** `SYS-CONTROL-PLANE` / `SYS-CONTROL-PLANE.CNT-*` / `SYS-CONTROL-PLANE.CNT-*.CMP-*`

## 1. Objective

Create a multi-product control plane that lets product teams define, govern and
deploy data-platform assets — databases, streams, logging pipelines, reports,
web interfaces, pipelines, components and agent tools — through a drag-and-drop
workspace canvas, with projects deployable from GitHub or a similar Git
provider, and enterprise governance, security, identity and observability built
into the foundation rather than added after the UI.

## 2. Decisions already made

| Decision | Choice | Rationale |
| :--- | :--- | :--- |
| Repository and D4 boundary | New repository `data-platform-control-plane` with its own `SYS-CONTROL-PLANE` D4 sidecar; the existing platform is `EXT-DATA-PLATFORM`. | Independent lifecycle and release cadence; clear ownership; the existing platform remains the runtime/data plane. |
| UI stack | React + TypeScript. | Mature drag-and-drop ecosystem (React Flow class of tools), typed API client, testable state model. |
| First deployment adapter | Database — Unity Catalog / Iceberg REST. | Proves desired-state planning, service-principal execution, contracts, governance and rollback on the platform's core asset type. |
| Isolation model | Logical security isolation per project/workspace first; physical isolation later through deployment targets. | Allows one control plane and one metadata store to manage many products now, while modelling multiple Kubernetes clusters or similar runtimes as future deployment targets. |
| Human identity | OIDC user identity. | Every human action is attributed to a user; token carries group/audience claims. |
| System-task identity | Product-aligned service principals; a product may have more than one principal (deploy, runtime, serve). | Runtime work is never performed as a human; principals are scoped to a project/workspace and project profile. |
| Authorization | OIDC security groups → versioned project profiles. | Groups are the membership source; profiles are the permission collections; server-side enforcement only. |
| Governance / observability | Embedded from Stage 0. | No deployment path, canvas write or identity operation bypasses contracts, policy, audit or telemetry. |
| Project source and deployment | Projects are deployable from GitHub or a similar Git provider via declarative project manifests, signed webhooks/polling and commit-pinned deployments; canvas edits can open reviewable pull requests. | Git provides review, history, repeatability and CI integration; deployments carry repository/commit provenance; no secrets in manifests. |
| Workflow engine | Flowable Open Source 8.0.0 (BPMN 2.0, Apache-2.0) as the process engine for approvals, lifecycle and policy workflows; API/deployer integrate via REST and external tasks, React provides the task inbox. | Open-source, PostgreSQL-backed BPMN engine with real human-task/approval semantics; avoids proprietary Camunda 8 production licensing, avoids building a custom approval state machine, and leaves Dagster as the data-pipeline orchestrator. |

## 2.1 User outcome: solve the "I don't trust this data" complaint

The most common complaint in data platforms is not missing features — it is
"I don't know whether this data is owned, fresh, healthy, correct, traceable or
safe to use." The plan therefore treats every asset as a **contract-backed,
observable data product** from Stage 2 onward, not just a deployment target.

Every asset must satisfy `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`
(`contracts/product-trust.schema.json`) and surfaces a user-facing **product
trust card** with:

- owner/team, contract ID and schema version, classification and lifecycle
  status (`draft`/`published`/`deprecated`/`retired`);
- freshness SLA, last successful run, freshness status and health status;
- data-quality checks, quarantine target, quality status and deployment gate
  (`block-publish`, `block-deploy` or `warn-only`);
- declared source/destination lineage plus runtime lineage/provenance fields;
- Git/deployment provenance (provider, repository, manifest path, commit SHA,
  deployment ID);
- project profile/access scope and discoverability;
- schema compatibility mode, deprecation policy and breaking-change approver;
- support contact and runbook, plus observability health checks, freshness
  metric and alert route.

A product with missing, failing or unverifiable required trust signals is
shown as untrusted/draft, and publish/deploy gates fail closed rather than
presenting false confidence.

## 2.2 Workflow engine decision

Approval, publishing, access-request and lifecycle steps are workflows with
human tasks, wait states, escalation, retries and audit requirements; they
should not be implemented as ad-hoc status columns in the control-plane API.

| Option | Fit | Decision |
| :--- | :--- | :--- |
| **Flowable Open Source 8.0.0** | Apache-2.0 BPMN/CMMN/DMN engines, PostgreSQL persistence, REST API, user tasks, compensation, external tasks; OSS edition has no bundled UI forms/apps after 7.0, but we already build the React UI. | **Chosen** for orchestration of approvals and asset lifecycle. |
| Temporal | MIT server, Python SDK, durable code workflows; strong for service orchestration/retries but no BPMN/human-task inbox out of the box. | Rejected for first cut; revisit if code-first infrastructure orchestration dominates. |
| Camunda 8 | Strong BPMN + Tasklist/Operate, but production self-managed use requires a commercial Enterprise licence; source-available licence not aligned with the open-source reference stack. | Rejected. |
| Dagster/Airflow | Data pipeline scheduling/DAG orchestration; no native human approval/task semantics. | Keep Dagster strictly for data pipelines. |
| Bonita / jBPM / Activiti | Heavier platform or legacy/embedded Java ecosystem. | Not selected now. |

**Integration contract:** Flowable runs as `CNT-WORKFLOW` (BPMN 2.0 process
definitions versioned in Git, PostgreSQL schema in `CNT-DB`, pinned image/digest
and JDK 17/Spring Boot 4 baseline). The API/deployer start processes, query and
complete human tasks and execute **Flowable external tasks** via REST; the
React/TS task inbox and workflow timeline go through the control-plane API only
(no direct Flowable UI/IDM exposure). User identity comes from OIDC through the
API; service tasks execute under the product service principal; every process
instance is correlated with deployment/audit IDs. Flowable DMN is optional for
governed approval routing, not a replacement for the RBAC/policy engine.

## 3. Scope

### In Scope

- Multi-product project/workspace/asset/link model with versioned state.
- User-facing searchable product catalog and product trust cards covering
  ownership, contracts, freshness/health, quality, lineage/provenance,
  compatibility/deprecation and access scope.
- Git-deployable project manifests from GitHub or similar Git providers
  (signed webhooks/polling, pinned commit, reviewable canvas pull requests).
- OIDC identity, security-group mapping and project-profile authorization.
- Product-aligned service-principal lifecycle/binding model.
- Deterministic deployment planner, apply/rollback workflow and adapters.
- Asset contract schemas and validation for all asset kinds.
- BPMN workflow orchestration (Flowable Open Source) for approvals, asset
  lifecycle and access/exception workflows with human tasks and external tasks.
- React/TypeScript drag-and-drop canvas, task inbox, trust cards and
  deployment/audit views.
- Audit, OTLP logs/metrics/traces and policy evidence from the first API step.
- Logical isolation now; deployment-target abstraction for physical runtimes
  (e.g. multiple Kubernetes clusters) later.

### Out of Scope

- Replacing existing platform services (Unity Catalog, Kafka, Dex, OTel,
  Grafana, Metabase, Supabase, Dagster, Spark, Flink) or building a second
  scheduler/metastore.
- Arbitrary free-form SQL or shell execution from the canvas.
- Runtime secrets in the browser, sidecar, docs or git history.
- Production physical multi-cluster deployment until Stage 7.
- Advanced cost/trade-off workflows and external marketplace features.

## 4. Prerequisites and dependencies

| Dependency | Type | Status | Blocker? |
| :--- | :--- | :--- | :--- |
| `SYS-CONTROL-PLANE` D4 sidecar and generated architecture views | repo architecture | done in Stage 0 foundation | no |
| `CONTRACT-CONTROL-PLANE-ASSET`, `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`, `CONTRACT-CONTROL-PLANE-PROJECT-MANIFEST` and `CONTRACT-CONTROL-PLANE-API` baseline contracts | contract | draft 0.1.0 present | no |
| `d4.policy.yaml` (`SYS-CONTROL-PLANE` high tier) | governance | present | no |
| `AGENT-CONTROL-PLANE-BUILDER` declarative agent profile | governance | present | no |
| Design-baseline `runtime.yaml` | assurance | present (empty observation) | no |
| Existing platform OIDC provider and platform APIs | external platform | existing in `data-platform` | for integration stages |
| Git provider (GitHub or similar) with webhook/polling API and branch protection | external platform | required by project deployment contract | for Stage 2/4/5 |
| Flowable Open Source 8.0.0 (BPMN 2.0; JDK 17+/Spring Boot 4) and PostgreSQL | workflow engine | selected; REST adapter, BPMN definitions and compose config implemented; live container smoke pending | no for substrate; needed for live approval drills |
| EWP / evidence / execution baseline and conformance gate | governance | done in Stage 0 (`docs/planning/control-plane.*.yaml`, CI conformance gate) | no |
| Threat model and observability contract | security / operations | done in Stage 0 (`docs/domains/delivery/control-plane/security/threat-model.md`, `docs/domains/delivery/control-plane/operations/observability-audit-contract.md`) | no |

## 5. Architecture baseline already established

- `system.arch.yaml` declares `SYS-CONTROL-PLANE` with:
  - `CNT-CANVAS` (React/TypeScript UI; canvas, deployment/audit view,
    access view, typed API client);
  - `CNT-API` (FastAPI control plane; catalog, RBAC, policy, contracts,
    deployment API, audit/telemetry);
  - `CNT-DEPLOYER` (job worker, deterministic planner, apply/rollback,
    product service-principal broker, database adapter);
  - `CNT-WORKFLOW` (Flowable BPMN process engine for approvals and asset
    lifecycle workflows, with external tasks executed by the deployer);
  - `CNT-DB` (PostgreSQL metadata store schema, including the Flowable schema);
  - `EXT-IDP` (platform OIDC provider), `EXT-DATA-PLATFORM`
    (existing platform runtime/control surfaces) and `EXT-GIT` (GitHub or a
    similar Git provider hosting project manifests);
  - `CNT-API.CMP-GITSYNC` (Git project manifest sync: signed webhooks,
    polling, pinned-commit import and canvas pull requests);
  - `CNT-API.CMP-TRUST` (product trust and health service: trust cards,
    freshness/quality/health aggregation and publish/deploy gate status) and
    `CNT-CANVAS.CMP-CATALOGVIEW` (catalog search and trust card UI);
  - `PER-BUILDER` and `PER-APPROVER` human roles.
- All control-plane containers/components/relationships are `planned` until
  implementation begins; D4 identifies them for tickets and code/test
  annotations.
- Generated architecture views are under `docs/domains/delivery/control-plane/architecture/`:
  `index.md`, `L1.*`, `L2.*`, and `L3-{api,canvas,deployer,db}.*` in Mermaid,
  Draw.io, PlantUML, Structurizr and Markdown.
- Contracts: `contracts/asset.schema.json` (asset definition baseline),
  `contracts/product-trust.schema.json` (required product trust contract),
  `contracts/project-manifest.schema.json` (Git-hosted project manifest) and
  `contracts/control-plane.openapi.yaml` (API baseline, including catalog/trust
  card endpoints).
- `docs/decisions.md` records the architecture decisions behind the plan.

## 6. Phases

### Stage 0 — Governance, security and architecture foundation (complete)

**Problem:** A control plane that becomes a deployment path without contracts,
identity design, policy and audit becomes privileged technical debt. The
foundation must make the safe path the default path.

**Changes:**

- D4 project scaffold (initially v2.6, upgraded through v2.11.0 to v2.14.0), own `SYS-CONTROL-PLANE` sidecar and diagrams.
- Baseline contracts (`CONTRACT-CONTROL-PLANE-ASSET`,
  `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`, `CONTRACT-CONTROL-PLANE-PROJECT-MANIFEST`,
  `CONTRACT-CONTROL-PLANE-API`), policy (`d4.policy.yaml`), agent profile
  (`d4.agents.yaml`) and design runtime snapshot (`runtime.yaml`).
- Threat model and observability/audit contract written (`docs/domains/delivery/control-plane/security/threat-model.md`, `docs/domains/delivery/control-plane/operations/observability-audit-contract.md`).
- EWP / evidence / execution baseline established and D4 assurance/conformance gates active in CI.
- CI gates for compile drift, ticket freshness, contracts, agent profiles,
  runtime validation and boundary-aware lint.

**D4 sidecar impact:** `SYS-CONTROL-PLANE` 30 nodes (5 containers, 20
components, 3 externals, 2 persons) and 34 planned relationships; 36 render
targets.

**Verification / gate:**

- `d4_doctor` clean; `compile-all --check` clean; determinism 36 targets
  byte-identical; linter 0 errors; policy/contracts/agents/runtime validate;
  tickets fresh; cross-boundary flows (9) reviewed and recorded.
- Stage 0 complete when EWP/evidence/execution baseline, threat model and
  observability contract are present and conformance gate is active.

### Stage 1 — Identity, authorization, audit and telemetry baseline (complete)

**Problem:** Every later feature depends on knowing who acted, what identity
executed, and which permissions allowed it.

**Changes:**

- OIDC user login (Authorization Code + PKCE) for the canvas; bearer token
  validation via JWKS/userinfo with issuer/expiry/audience checks.
- Security groups from OIDC claims mapped to versioned **project profiles**
  (permission collections such as `asset.read`, `asset.write`, `asset.deploy`,
  `deployment.approve`, `database.write`, `audit.read`).
- Product-aligned service principals modelled in the metadata store:
  multiple principals per product (e.g. deploy/runtime/serve), each bound to a
  workspace/project and a project profile; client-credentials tokens only in
  backend/deployer workers, never in the browser.
- Server-side permission checks on every API route; UI reflects permissions
  but is never the authority.
- Immutable audit records carrying `initiator` (user or service principal),
  `executed_as` (the product principal), project profile, action, resource and
  rationale.
- OTLP logs, metrics, traces and audit events emitted with correlation IDs
  from the first endpoint.

**D4 sidecar impact:** `CNT-CANVAS.CMP-APICLIENT`/`CMP-ACCESSVIEW`,
`CNT-API.CMP-RBAC`, `CMP-AUDIT`, `CNT-DEPLOYER.CMP-SPBROKER`,
`CNT-DB.CMP-SCHEMA`; relationships `REL-*-IDP-*`,
`REL-CANVAS-API-*`, `REL-API-*`, `REL-DEPLOYER-*`.

**Verification / gate:**

- Unit/integration RBAC tests: anonymous → 401, wrong group/profile → 403,
  allowed profile → 200/201; audit records for every mutation; telemetry visible
  in OTLP pipeline; no service-principal secret ever returned by UI/API.

### Stage 2 — Control-plane substrate and asset model (substrate delivered)

**Problem:** The canvas needs a typed, versioned domain model before it can
be safe or testable.

**Changes:**

- PostgreSQL schema and migrations for projects, workspaces, assets,
  source/destination links, project profiles, security-group mappings,
  product service-principal bindings, environments, deployment targets,
  deployments/plans, approvals and audit index.
- Git project source model: connected provider (GitHub/GitLab/generic),
  repository, branch/path, pinned commit SHA, sync/webhook receipts and
  provider credentials references (secret store references only, never
  inline secrets or manifest content).
- Implement the declarative `Project` manifest contract
  (`contracts/project-manifest.schema.json`): parse, validate and import
  projects/workspaces/assets/service-principal declarations from a pinned
  commit; expose sync/webhook endpoints from the OpenAPI contract.
- API for CRUD, graph validation and deployment plan preview, aligned with
  `contracts/control-plane.openapi.yaml`.
- Product catalog and trust-card read model (`CMP-TRUST`): search/filter
  products/assets visible to the caller's project profiles, with owner,
  contract/version, classification, lifecycle, freshness/health, quality gate,
  lineage/provenance, Git/deployment provenance, access and compatibility.
- Persist trust snapshots and gate results with source timestamps; surface a
  stale/unknown indicator instead of inventing health.
- Define workspace/environment model: project → workspace → environment →
  deployment target (logical now; physical target reference later).
- Add the Flowable workflow engine integration: pinned Flowable OSS image and
  PostgreSQL schema, versioned BPMN process definitions in Git, REST adapter
  for starting processes, querying/completing human tasks and fetching/
  completing external tasks; correlate workflow instances with deployment and
  audit IDs.
- Add optimistic concurrency/versioning for assets and workspaces.
- Seed a reference workspace and asset graph in tests.

**D4 sidecar impact:** `CNT-API.CMP-CATALOG`, `CMP-CONTRACTS`, `CMP-TRUST`,
`CMP-GITSYNC`, `CMP-DEPLOYAPI`, `CNT-WORKFLOW.CMP-ENGINE`,
`CNT-DB.CMP-SCHEMA` and `CNT-CANVAS.CMP-CATALOGVIEW` become
implementation-bearing; relationships `REL-API-GIT-01`, `REL-GIT-API-01`,
`REL-CANVAS-API-05`, `REL-API-API-06`, `REL-API-WORKFLOW-01`,
`REL-WORKFLOW-DB-01`, `REL-API-DB-05`, `REL-API-DATAPLATFORM-02`,
`REL-CANVAS-API-*`, `REL-API-API-*`, `REL-API-DB-*`.

**Verification / gate:** migrations apply cleanly; API contract tests; graph
validation tests; manifest import round-trip at a pinned commit; catalog search
returns only profile-visible assets; trust card renders required fields and
marks stale/unknown status; a versioned BPMN process can be started, a human
task completed via API and an external task completed by the worker; workflow
instance/deployment/audit IDs correlate; audit/telemetry coverage on mutations;
D4 annotations and tests; `compile-all --check` and linter green.

### Stage 3 — Asset contracts and validation (complete)

**Problem:** Assets must satisfy governance requirements before they can be
planned or deployed.

**Changes:**

- Kind-specific schemas extending `contracts/asset.schema.json` for database,
  stream, logging, report, web interface, pipeline, component and agent tool.
- Enforce naming/ownership/classification/freshness SLA/schema version/
  contract ID/project profile/service-principal binding; reject dangling
  source/destination links and missing DQ/quarantine paths where required.
- Enforce `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`: quality checks and deployment
  gate, lineage/provenance mode and source system, schema compatibility and
  deprecation policy, breaking-change approver, health/freshness observability,
  support contact/runbook and discoverability.
- Publish validation errors with machine-readable field paths and audit the
  rejection; policy checks run before any plan is persisted.
- Add contract tests and example valid/invalid fixtures, including a
  trust-card/publish-gate acceptance test for missing/stale/failing trust
  data.

**D4 sidecar impact:** `CNT-API.CMP-CONTRACTS`, `CMP-POLICY`, `CMP-TRUST`;
contracts in `d4.contracts.yaml` and `docs/planning/*.ewp.yaml`.

**Verification / gate:** valid fixtures accepted; every invalid fixture
rejected with the right error; quality/SLA/compatibility gates block publish
or deploy per `deploymentGate`; trust card shows `untrusted`/`draft` for
missing required trust data; contract validation and evidence recorded.

### Stage 4 — Deployment engine and database adapter (complete)

**Problem:** Defining assets is only useful when changes can be applied safely,
idempotently and reversibly.

**Changes:**

- Durable deployment jobs in PostgreSQL; job worker leases, retries and
  failure recording; no second scheduler.
- Deterministic plan engine: diff desired vs observed state, ordered
  dependency graph, policy check, plan hash and human-reviewable summary.
- Approval flow implemented as versioned Flowable BPMN processes: deployment
  plan submitted -> trust/policy checks -> human approval task(s) in the React
  inbox -> approval recorded -> apply/rollback external tasks executed by the
  deployer. Approval records include approver identity, task ID, process
  instance ID, process definition version, correlation/deployment ID and
  immutable audit record. Flowable runs `CNT-WORKFLOW` on PostgreSQL with a
  one-way adapter from API/deployer (no direct browser access to Flowable UI).
- Trust gate in plan/apply: block plan/apply when required freshness, quality
  or compatibility checks fail (respecting `deploymentGate`), show trust-card
  warnings, and record the gate result in the plan/audit record (implemented in
  `deployer/policy.py` and `deployer/engine.py`).
- Apply/rollback executor: idempotent step execution, progress recording,
  rollback to prior revision, audit and telemetry per step.
- Product service-principal broker obtains scoped client-credentials tokens
  per product/principal for runtime work (`executed_as` recorded).
- Git-sourced deployments: accept a project manifest from a GitHub or similar
  provider via verified signed webhook or polling, pin the resolved commit SHA,
  validate/contract-check, plan and apply through the same approval path;
  record repository, commit SHA and manifest path on every deployment and audit
  record. Optionally report deployment status back to the provider.
- Database adapter (first): Unity Catalog / Iceberg REST schema/table/grant
  operations with classification, contract and DQ enforcement.

**D4 sidecar impact:** `CNT-DEPLOYER.*`, `CNT-WORKFLOW.CMP-ENGINE` and
`REL-DEPLOYER-*`, `REL-API-WORKFLOW-01`, `REL-WORKFLOW-DB-01` become active;
database adapter is the first implementation proof of
`CNT-DEPLOYER.CMP-DBADAPTER`.

**Verification / gate:** plan/apply/rollback tests against ephemeral or
sandbox UC/Iceberg target; RBAC/permission-denied tests; idempotency tests
(second apply is a no-op); Git manifest deployment from a pinned commit with
signature verification and commit provenance; audit and telemetry assertions;
database adapter end-to-end evidence recorded.

### Stage 5 — React/TypeScript canvas UX (complete)

**Problem:** Users need to author and review topologies without bypassing
governance.

**Changes:**

- React/TypeScript SPA: project/workspace switcher, asset palette by kind,
  drag-and-drop canvas, source/destination link editor, environment and
  deployment-target selector.
- Deployment preview: ordered plan, policy checks, required approvals, rollback
  point, source repository/commit and audit/telemetry links.
- Workflow/task inbox and workflow timeline: list human tasks assigned through
  project profiles, claim/complete with rationale, show approval history,
  process definition version, external-task progress and links to deployment/
  audit records; workflows are served via the control-plane API, never direct
  Flowable UI/IDM access from the browser.
- Product catalog and trust card view: searchable products, owner/contract/
  classification, freshness/last-successful-run, quality and health status,
  lineage/provenance, Git/deployment provenance, access scope, compatibility/
  deprecation and support/runbook links.
- Git workflow: export the current project/workspace manifest and open a
  reviewable pull request against the configured Git provider connection (or
  switch to direct/manual mode where no Git connection is configured); browser
  never holds provider secrets.
- Project profile/group view (read-only effective permissions and bound
  service principals; no credentials).
- Typed OpenAPI client with OIDC bearer tokens; RBAC-aware rendering; optimistic
  UI updates with server validation errors surfaced (implemented under
  `src/ui/` with Vitest/Testing Library tests).
- Accessibility and usability baseline; browser tests for core flows.

**D4 sidecar impact:** `CNT-CANVAS` components including
`CNT-CANVAS.CMP-CATALOGVIEW` become active; UI tests and annotations added.

**Verification / gate:** UI tests for drag/drop/link/edit/plan/apply/rollback
preview; RBAC UI tests; accessibility checks; no client-side permission bypass;
audit/telemetry coverage.

### Stage 5.1 — Alembic design system for the canvas UI (complete — CP-T-100)

**Problem:** The canvas UI has a single hand-tuned palette and no theme
surface, so the Alembic identity (Data → Information → Insight → Action) and
the three end-user themes from the design-system specification are not
expressed.

**Changes:**

- Token layer (`src/ui/src/styles/themes.css`) with `optical-prism`,
  `mission-control` and `architectural-atelier`; theme module and switcher
  (`CMP-THEME`, `REL-CANVAS-THEME-01`); token-only component styling with the
  DIKW accent mapping; tabular numerals for metrics; specification fonts.
- **Verification:** Vitest coverage for the theme module, switcher and the
  token-only rule; pytest and UI suites green; visual check of every view in
  the three themes; D4 gates green.
- Layout hierarchy and DIKW signature components wait for the missing
  sections of the specification.
- **Delivered:** `themes.css`, `theme.ts`, `ThemeSwitcher`, `AssetNode`, the
  token-only `styles.css`, bundled specification fonts, `DEC-CP-015`,
  `EWP-CONTROL-PLANE-07` and the three-theme visual evidence under
  `docs/evidence/ui-theme/`.

### Stage 5.2 — DIKW UX redesign (delivered — CP-T-105 to CP-T-110)

**Problem:** The canvas UI has a token layer but a single-page layout: top tabs,
an always-visible selector panel with inline creation forms, no contextual
actions and no keyboard navigation. The revised design-system specification
requires the DIKW layout, the 4-stage rail, one action accent, compact raw
layers and a command palette.

**Changes (delivered, test-first):**

- P0 token and theme-layer migration to the revised specification; zero-flash
  theme script; font and status-token decisions (`CP-T-106`).
- P1 app shell: top bar with breadcrumbs, left nav rail, contextual action
  rail, context header with the DIKW rail, command palette (`CP-T-107`).
- P2 Workspace and Catalog views (`CP-T-108`); P3 Deployments, Tasks and
  Access views (`CP-T-109`); P4 responsive rules, keyboard shortcuts, state
  polish and AA contrast (`CP-T-110`).
- **Verification:** design review of `docs/planning/alembic-ux-design.md` and
  the prototype; per-phase Vitest coverage (128 UI tests); three-theme and
  three-width visual checks; D4 gates green after every phase.
- **Delivered:** the guide review, the UX design document and the static
  prototype with screenshots (`docs/planning/ux-prototype/`); the shell, the
  five DIKW views, the command palette, dialogs, the bottom sheet and the
  derived AA foregrounds; `DEC-CP-016`, `DEC-CP-017` and `DEC-CP-018`;
  `EWP-CONTROL-PLANE-10` to `EWP-CONTROL-PLANE-13`; visual evidence under
  `docs/evidence/ui-theme/`.
- **Open:** the design guide's layout and component sections beyond §5 are
  still unwritten; the layout follows `docs/planning/alembic-ux-design.md`.


### Stage 5.3 — Workflow integrity and observability (delivered — CP-T-120)

**Problem:** Deployment approvals currently precede plan generation, so an
approver cannot review the plan hash/gate they authorize; self-approval is only
blocked later at apply; tasks lack project/workspace scoping, claim controls and
completed-history APIs; the shared Docker image healthcheck marks the deployer
worker unhealthy; UI tests are not run in CI.

**Changes:**

- Generate/persist the deterministic plan and gate result before creating the
  Flowable approval task; include plan hash, summary and gate result in task
  variables, workflow-instance metadata and task API; store the approved plan
  hash; re-plan and verify unchanged state before apply, failing closed on
  `plan_changed` or mismatched approval.
- Enforce separation of duties and project/workspace/candidate-profile visibility
  at task completion; require rationale for approve/reject; add claim/unclaim
  APIs and audit; update workflow-instance status on decisions and external
  tasks; expose deployment approvals and workflow-instance history APIs with
  deployment RBAC.
- Add migration 0003 for deployment initiator/executed-as kinds and approval
  plan hash; update OpenAPI 0.5.0 and UI task/deployment views to consume plan
  binding facts and approvals API.
- Remove the inherited API healthcheck from the shared image (API/UI keep
  explicit healthchecks), add Flowable healthcheck where available, and run UI
  tests/build plus compose config validation in CI.

**Verification / gate:** focused red→green backend/UI tests, PostgreSQL
migration tests, live Flowable approval/apply/rollback smoke, compose health,
and D4 assurance/conformance/linter gates.

### Stage 6 — Additional asset adapters

**Status:** delivered in v0.9.0 — Stage 6.1 stream (`CP-T-121`), Stage 6.2 logging sink (`CP-T-122`), Stage 6.3 report (`CP-T-123`), and Stage 6.4–6.7 web interface, pipeline, component and agent-tool (`CP-T-124`–`127`) adapters delivered with governed plan/apply/rollback, service-principal attribution, audit/telemetry and live reference drills; all eight asset kinds are deployable. Git provider sync/adapters are active from the Stage 2 substrate.

**Problem:** Expand product coverage after the deployment pattern is proven by
the database adapter.

**Changes (each follows the same plan/apply/rollback + service-principal +
audit/telemetry contract):**

- Stream → Kafka topics and Apicurio schema registration.
- Logging sink → OTel collector routes, observability tables and Grafana
  dashboards.
- Report → Grafana dashboards / Metabase questions.
- Web interface → static nginx/Supabase-backed app.
- Pipeline → Dagster jobs + Spark/Flink runtime.
- Component → FastAPI service/container.
- Agent tool → read-only allow-listed tool contract.
- Git provider adapters: GitHub App/API + webhook (first-class) and a generic
  Git/GitLab-compatible provider adapter; secrets stored only in the control
  plane's secret store and referenced by connection ID.

**D4 sidecar impact:** new adapter components / relationships as each adapter is
designed; contracts extended per kind.

**Verification / gate:** per-adapter sandbox tests, idempotency, rollback,
permission and audit/telemetry coverage.

### Stage 7 — Environment abstraction, physical isolation and multi-runtime

**Status:** delivered in v0.10.0 — `CP-T-070`, `EWP-CONTROL-PLANE-20`: logical/physical target registry with capabilities/region/health/quotas/network hooks, smoke validation, workspace pinning, engine capability/health/quota enforcement and explicit cross-workspace link approvals with classification checks; actual K8s namespace/network-policy execution and backup/restore/chaos drills are handled in Stage 8 operational hardening.

**Problem:** Projects eventually need isolation across multiple Kubernetes
clusters or similar runtimes — not just logical database scoping.

**Changes:**

- Formalize `DeploymentTarget` as logical or physical runtime target
  (compose, Kubernetes cluster, managed runtime) with capability/region
  metadata, credentials reference (never inline secrets) and health.
- Workspace-to-target mapping and scheduling; namespace/project isolation,
  resource quotas and network policy hooks.
- Cross-workspace source/destination links require explicit approval and
  contract/classification checks.
- Multi-runtime registration and target smoke validation; logical workspaces
  can move to or be pinned to physical targets.
- Backup/restore, chaos/failure drills and capacity/latency checks for control
  plane and managed targets.

**D4 sidecar impact:** add deployment-target / runtime adapter components and
relationships; update diagrams and contracts.

**Verification / gate:** multi-environment and physical isolation tests,
permission boundary tests, failover/drill evidence, operational runbooks.

### Stage 8 — Operational hardening and release readiness

**Status:** delivered in v1.0.0 — `CP-T-080`, `EWP-CONTROL-PLANE-21`: readiness probes for PostgreSQL/Flowable/OIDC-JWKS, versioned SLO/alert configuration, worker heartbeats, audited break-glass/rotation/drill operations, dual-secret Git webhook rotation, PostgreSQL backup/restore verification, runbooks and live backup/restore + Flowable outage/recovery drills. Production backup encryption/WORM, Kubernetes namespace/network-policy execution and secret-manager automation remain documented infrastructure follow-ups.

**Problem:** Enterprise readiness requires proof under failure and an
operable, documented service.

**Changes:**

- Runbooks, on-call/owner map, SLOs and alerts for API/worker/DB/workflow
  engine/IdP/adapters.
- Flowable image/JDK/Spring upgrade, schema migration, process-definition
  versioning and in-flight instance migration/rollback plan; backup/restore of
  Flowable + control-plane schemas.
- Secret rotation, key rotation and break-glass procedures (with audit).
- Backup/restore and disaster-recovery tests.
- Capacity/latency and concurrency tests; migration/upgrade playbook.
- Final security review of cross-boundary flows and evidence closure.

**Verification / gate:** release checklist, evidence bundle, policy
conformance, zero unwaived errors, documented residual risks.


## 6.1 Base working local reference (complete — CP-T-090)

**Problem:** The Stage 0–4 substrate is testable in isolation but not yet a
usable base control plane: the UI has no runnable app shell, direct API project
creation cannot register product service principals, compose has no migration/
workflow bootstrap, the Unity Catalog adapter talks to UC table create/update
endpoints that cannot create managed Iceberg tables, and the external-task path
can double-apply an approved job.

**Changes:**

- Add service-principal registration/list, workspace deployment history,
  project teardown and a durable `control_plane.core.bootstrap` command (migrations,
  profile sync, bundled BPMN definitions) with server-side RBAC and audit.
- Wire reference compose: bootstrap, API, deployer, Flowable, PostgreSQL and a
  built React/TypeScript UI service on the shared `data-platform_default`
  network; use data-platform Dex issuer/JWKS, UC token exchange, keyvault broker
  and configured product-principal client credentials (no secrets committed).
- Make `UnityCatalogAdapter` exchange product tokens for UC tokens, create
  namespaces/tables via Iceberg REST, normalize server-managed properties and
  logical owner, update properties through Iceberg REST commits, translate
  logical grant principals to token subjects, and drop created tables on
  rollback. Make external-task handling idempotent for already-applied jobs.
- Implement the UI app shell (OIDC PKCE login, project/workspace/service
  principal/asset creation, canvas, catalog/trust observation, deployment
  preview/actions, task inbox, access view) and production build.
- Add a repeatable live drill script that creates a new project, defines a
  workspace and assets, requests/approves plan+apply through Flowable, verifies
  the Unity Catalog table/grants, rolls back, verifies removal and tears down.
- Browser login/API hardening (`CP-T-091`): allowlist configured UI origins via
  API CORS middleware and add a public-client OIDC authorization-code token
  backchannel so the SPA exchanges PKCE codes server-side without cross-origin
  fetches to Dex `/token`, while API calls carry explicit CORS headers.

**Verification / gate:** focused red→green tests for repository/API/adapter/
engine/worker/UI; D4 checks/EWP/evidence updated; `docker compose` live e2e drill
against the platform Dex + Unity Catalog with evidence recorded.

## 7. Identity and access model (cross-cutting detail)

```text
Human user
  └─ OIDC login (Authorization Code + PKCE)
       └─ security groups in OIDC claims
            └─ project profile assignment
                 └─ permissions checked server-side per action

Product task / system action
  └─ product service principal (could be multiple per product:
       deploy / runtime / serve)
       └─ client-credentials token (backend/deployer only)
            └─ scoped to project/workspace profile
                 └─ executes work; audit records executed_as = principal
```

- Every mutating action is auditable as `initiator` → `executed_as` with the
  project profile used.
- Profiles are versioned collections of permissions, not user IDs; adding a
  security group is an explicit, reviewed mapping change.
- No direct user-specific overrides; no browser-held service-principal secrets.
- Cross-project/cross-workspace access goes through explicit group/profile
  grants and, where data moves, approved source/destination links.

## 8. Observability and security baseline

- **Audit:** immutable records for project/workspace/asset/profile/link/
  deployment/approval/identity changes, with actor, principal, outcome,
  correlation ID and rationale.
- **Telemetry:** OTLP logs/metrics/traces from API and deployer; traces wrap
  plan/apply/rollback and adapter calls; no PII or secrets in attributes.
- **Metrics:** request latency/errors, authorization denials, plan/apply
  duration and failures, rollback rate, job queue depth, adapter error rate.
- **Security:** fail-closed authorization and IdP errors; least-privilege
  profiles; secrets only via environment/secret store; classification and
  resilience metadata required for cross-boundary flows; security review for
  changes to `EXT-*` relationships.
- **Governance:** contracts/policy/evidence checked in CI; `d4 policy`,
  `d4 conformance`, `d4 assure`, and drift checks are release gates.
- **Product trust:** trust cards must show explicit `fresh`/`stale`/`unknown`
  freshness and `healthy`/`degraded`/`unhealthy`/`unknown` health with source
  timestamps; missing or failing required quality/compatibility/SLA gates are
  shown and block publish/deploy according to `deploymentGate`.

## 9. Work breakdown

The D4 compiler produced [`tickets.md`](tickets.md) from the planned sidecar
entities. Ticket IDs (`D4-T-*`) are stable local IDs until filed in a tracker;
write real tracker IDs back into `plan_refs` in `system.arch.yaml` as stages
are approved. Generated tickets cover every planned container, component,
relationship, external and person; filter by stage when filing.

## 10. Rollout and verification

- [x] CI pipeline: compile drift, determinism, tickets freshness, contracts,
      agents, runtime validation, policy validation, boundary-aware lint,
      PostgreSQL-backed tests and assurance/conformance gate.
- [x] Stage 0 completion: threat model, observability contract, EWP/evidence/
      execution baseline, assurance + conformance gate.
- [x] Stage 1 identity/audit/telemetry acceptance tests green (21 baseline tests).
- [x] Stage 2 substrate: PostgreSQL schema/migrations, catalog/trust-card API,
      optimistic concurrency, Git manifest sync/signed webhooks/canvas PR
      export, Flowable REST/BPMN integration tests and D4 annotations green.
- [x] Stage 2/3 completion: kind-specific asset contract fixtures and strict
      configuration validation for all eight asset kinds; publish/deploy gate
      coverage for freshness/SLA/quality/compatibility/deprecation;
      live Flowable container smoke and React task inbox/timeline/UI remain
      follow-ups in CP-T-042/CP-T-050.
- [x] Stage 4: durable deployment jobs with leases/retries, deterministic
      dependency-ordered plans, trust/separation-of-duty policy gates,
      product service-principal token broker, Unity Catalog/Iceberg REST
      adapter, apply/rollback executor and per-step audit/telemetry evidence.
- [x] Stage 5 canvas UI acceptance, accessibility and RBAC tests (Vitest 20 passed, tsc/vite production build; OIDC PKCE live login verified).
- [x] Base working local reference: create project/workspace/assets/service principals, plan, approve/apply, verify UC tables/grants and rollback with namespace cleanup (`CP-T-090`; live `scripts/control-plane-e2e.py` drill).
- [x] Browser login/API CORS allowlist and OIDC token backchannel (`CP-T-091`): explicit origin allowlist, public API token-exchange backchannel, UI tokenEndpoint support and live PKCE/CORS verification.
- [x] Phase 5.3 workflow integrity (`CP-T-120`) acceptance and evidence: plan-bound approvals, task authorization/claim controls, workflow history APIs, migration 0003, OpenAPI 0.5.0, deployer/Flowable healthchecks and CI UI/compose gates.
- [x] Stage 6.1 stream adapter (`CP-T-121`): Kafka topic + Apicurio schema plan/apply/rollback, multi-adapter engine dispatch, OpenAPI 0.6.0 and live stream drill.
- [x] Stage 6.2 logging sink adapter (`CP-T-122`): `platform.<signal>` telemetry topic retention/cleanup + governed Grafana dashboard plan/apply/update/rollback, OpenAPI 0.7.0 and live logging drill.
- [x] Stage 6.3 report adapter (`CP-T-123`): Grafana dashboard/Metabase question plan/apply/update/rollback, OpenAPI 0.8.0 and live report drill.
- [x] Stage 6.4–6.7 web interface, pipeline, component and agent-tool adapters (`CP-T-124`–`127`): Supabase Storage manifests, Dagster validation, Portainer containers and live drill (OpenAPI 0.9.0).
- [x] Stage 7 deployment targets, isolation hooks and cross-workspace approvals (`CP-T-070`): OpenAPI 0.10.0, migration 0004 and live target/cross-workspace drill.
- [x] Stage 8 operational hardening (`CP-T-080`) and final v1.0.0 release readiness: OpenAPI 1.0.0, migration 0005, live operations/backup/restore/chaos drill and release evidence bundle.
- [x] Docs, diagrams, tickets and evidence regenerated and committed per stage; final release bundle generated for v1.0.0.

### Phase E — Git proposal client and UI-managed promotion (delivered, v1.1.0)

**Traceability:** `DP-T-013`, `DEC-CP-026`, `EWP-CONTROL-PLANE-22`.

- Project repository binding and `git-managed`/`ui-managed` delivery modes;
  Forgejo/Gitea provider support with real branch/commit/PR operations and
  base-commit concurrency checks.
- Proposal API/UI ("Save and propose change") with PR link, commit SHA,
  pipeline status and manifest drift display.
- Immutable project versions and UI-managed promotion (`develop` -> `uat` ->
  `production`) with diff, separation-of-duties approval and rollback through
  the platform Deployment API only; git-managed projects reject UI promotion.

## 11. Risks and mitigations

| Risk | Mitigation |
| :--- | :--- |
| Control plane becomes a privileged bypass around platform governance | Enforce contracts/policy before plans; all execution via product service principals; audit every step; conformance gate. |
| Confused deputy between user identity and service-principal identity | Explicit `initiator` vs `executed_as`; no human token used for system tasks; client-credentials tokens only in backend. |
| UI leaks service-principal credentials or permissions diverge from server | Server-side authorization only; no credentials in browser; RBAC tests and UI read-only views. |
| Deployer partially applies a plan | Idempotent steps, plan hash, durable job state, rollback checkpoints, retry/failure tests. |
| Logical isolation inadequate for sensitive products | Deployment-target abstraction and Stage 7 physical isolation; classification/profile gates from Stage 1. |
| Contract drift across asset kinds | JSON Schema versioning + D4 contracts; reject invalid assets before planning; fixtures/contract tests. |
| Multi-runtime complexity arrives before the core is stable | Stage 7 deferred; target model included in Stage 2 schema, adapters limited to database first. |
| IdP outage blocks all operations | Fail-closed behavior documented; token/JWKS caching; operational runbook/SLO in Stage 8. |
| Spoofed/replayed Git webhooks or secret leakage in Git manifests | HMAC/signature verification, replay window, pinned commit SHA, provider credential references only; secret scanning/required checks in Git provider; no secrets in manifests. |
| Git provider outage blocks deployment sync | Retry/backoff, polling fallback, cached last-known manifests; deployments reference already-pinned commits; operational runbook. |
| Trust card shows stale/misleading health or false confidence | Store source timestamps and explicit `unknown`/`stale` states; fail closed on unavailable required gates; tests for missing/failing trust data. |
| Breaking schema/contract change breaks consumers | Compatibility mode and breaking-change approval enforced before publish/deploy; deprecation policy and contract compatibility checks in Stage 3. |
| Flowable JVM/Spring upgrade coupling and operational overhead | Pin Flowable/OSS image digest, JDK 17/Spring Boot 4 baseline; keep integration behind narrow REST/external-task adapter; CI version/upgrade tests; backup/restore and runbook in Stage 8. |
| Workflow engine outage blocks approvals or deployments | Fail closed with no auto-approval/back-door; correlate and retry idempotently; surface engine health in trust/deployment state; restore from PostgreSQL backup. |
| Process definition drift or BPMN sprawl | Version BPMN definitions in Git with review; constrain to an approved BPMN subset; process version recorded on approvals/deployments; no direct Flowable UI edits. |
| Confusing workflow engine with data scheduler | Explicit boundary: Flowable handles human/approval/lifecycle workflows; Dagster remains the data-pipeline orchestrator. |

## 12. Stage 0 checklist and next actions

- [x] D4 tooling scaffolded and upgraded to v2.14.0 and vendored in repo.
- [x] Product display names renamed to Alembic (traceability IDs, repository names and
      infrastructure identifiers unchanged) and the D4 v2.11 anatomy candidate adopted
      as the project theme (`themes/anatomy.yaml`).
- [x] Own `SYS-CONTROL-PLANE` sidecar with planned containers/components/
      externals/persons/relationships and render targets.
- [x] Generated architecture views (Mermaid/Draw.io/PlantUML/Structurizr/
      Markdown/index) and tickets under `docs/`.
- [x] Baseline asset, product-trust, project-manifest and API contracts;
      policy high-tier assignment; agent profile; design runtime snapshot.
- [x] Product trust card/health service and catalog view modelled in the D4
      sidecar with trust snapshot and runtime-observation flows.
- [x] `EXT-GIT` and `CNT-API.CMP-GITSYNC` modelled in the D4 sidecar with
      signed-webhook and manifest-sync flows.
- [x] Workflow engine evaluated; Flowable Open Source 8.0.0 selected and
      modelled as `CNT-WORKFLOW` with API/external-task and PostgreSQL flows.
- [x] README, MIT license, architecture overview and decision log.
- [x] Threat model and observability/audit contract written.
- [x] Baseline EWP/evidence/execution artifacts and `d4 assure`/`conformance`
      CI gate.
- [x] Stage 0 design review recorded; Stage 1 and Stage 2 substrate delivered.

## 8. Domain-aligned package and documentation layout (delivered, v1.2.0)

- Execute `CP-T-141` under `DEC-CP-027` / `EWP-CONTROL-PLANE-23`: organize
  `src/control_plane/` into bounded-context packages and move hand-written docs to
  `docs/domains/delivery/control-plane/` while keeping D4 planning/evidence paths
  and deterministic architecture outputs stable.
- Publish the control-plane architecture and selected docs into the data-platform
  documentation site through the checked-in snapshot and drift check.

### Verification gates

- [x] Backend pytest (207 passed with PostgreSQL 16.9), UI Vitest (135 passed)/build and Compose config updated for new imports.
- [x] D4 doctor/compile/tickets/contracts/EWP/evidence/execution/linter green; docs links and central snapshot sync check pass.
- [x] Docs links and central snapshot sync check pass; evidence refreshed (`EVD-CONTROL-PLANE-40`, `EVD-CONTROL-PLANE-41`).

## 9. D4 v2.14.0 tooling adoption (delivered)

- Execute `CP-T-143`: refresh vendored tools/schema/skills/harnesses to D4
  v2.14.0, adopt the v2.12+ anatomy candidate tokens (`auto_node_height`,
  `display_width`, monochrome tints) and v2.13/v2.14 shared label metrics,
  regenerate architecture artifacts/SVGs/tickets, and keep D4/assurance/
  conformance plus backend/UI/compose gates green.

## 10. P0 authentication hook-order fix (delivered, v1.2.3)

- Execute `CP-T-144` / `DEC-CP-029` from the Zava acceptance bug: keep all
  hooks above the authenticated/logged-out early return, add a callback-login
  regression test, redeploy v1.2.3, and confirm the live OIDC login flow with
  Zava Playwright Test 01.


## 11. Zava acceptance feedback release (delivered, v1.2.4)

- Execute `CP-T-145`–`CP-T-149` / `DEC-CP-030` from Zava feedback 004–011:
  project description/edit/profile guidance, full asset metadata and
  kind-specific config + edit path + clean link payloads, governed source
  connections with `secret://` validation/discovery, governed pipeline
  ingestion triggers with history, task inbox auto-refresh and builder
  deployment fetch gating. Bump to v1.2.4, regenerate contracts/D4 artifacts,
  rebuild/redeploy the stack and re-run Zava acceptance tests live.


## 12. Zava feedback 012: broker authentication fix (delivered, v1.2.5)

- Execute `CP-T-150` / `DEC-CP-031`: authenticate `HttpSecretBrokerClient`
  calls with OIDC client-credentials tokens, wire API/deployer clients,
  distinguish redacted auth failures, rebuild/redeploy v1.2.5 and verify live
  source validation/table discovery through the KeyVault broker.


## 13. Zava feedback 015: Silver/Gold transformation trigger (delivered, v1.2.6)

- Execute `CP-T-151` / `DEC-CP-032`: add transformation-run migration/API/UI
  mapping Silver/Gold to platform Dagster jobs with audit/history, bump to
  v1.2.6 and verify live with Zava Test 09.


## 14. Zava feedback 017: report definitions, visuals/filters and query preview (delivered, v1.2.7)

- Execute `CP-T-152` / `DEC-CP-033`: extend report contract/planner/adapter/UI
  with dataset binding, metrics/dimensions, panels/visuals, filters, refresh
  mapping and query preview validation; map Gold-only datasets to Cube SQL data
  panels/Metabase questions; bump to v1.2.7 and verify live with Zava Test 12.


## 15. Zava feedback 018 minor observation: Dagster run status reconciliation (delivered, v1.2.8)

- Execute `CP-T-153` / `DEC-CP-034`: add migration 0009 status enums, Dagster
  `runOrError` lookup and fail-open status reconciliation for ingestion and
  transformation run history; bump to v1.2.8 and verify live convergence.


## 16. Zava feedback 021: Git provider credentialsRef binding and local seeding (delivered, v1.2.9)

- Execute `CP-T-154` / `DEC-CP-035`: expose and persist credentialsRef in
  repository binding/UI, resolve configured provider references through the
  broker, seed the local Forgejo token into OpenBao at setup, bump to v1.2.9
  and verify proposal creation live without manual secret commands.
