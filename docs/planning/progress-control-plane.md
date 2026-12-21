# Progress Log: PLAN-CONTROL-PLANE-01

**Related:** [Plan](control-plane-plan.md) · [Tasks](tasks-control-plane.md) · [Architecture](../domains/delivery/control-plane/architecture/overview.md) · [Decisions](../decisions.md) · [D4 tickets](tickets.md)

**Subject:** PLAN-CONTROL-PLANE-01
**Rule:** Add a dated entry at the end of every work session. Newest entry at
the top. Never delete entries; corrections are new entries referencing the old one.

---

## 2026-12-21 — Zava feedback 021 Git provider credentialsRef and local token seeding (delivered, CP-T-154 / v1.2.9)

**Status after session:** delivered — Git proposals work from configured broker credentials

### Completed

- [x] Exposed/persisted `credentialsRef` in project repository source/binding and GitView UI with default `secret://control-plane/git/forgejo/token`.
- [x] Validated secret references and passed project `credentialsRef` through proposal, drift, canvas-PR and status provider calls to broker resolution with fail-closed errors.
- [x] Updated `control-plane-up.sh` to seed configured Forgejo provider token into OpenBao; documented local path.
- [x] Bumped version/OpenAPI/contract to **1.2.9**, tests/D4/planning/evidence updated, stack redeployed and live proposal flow verified.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Evidence Added

- `EVD-CONTROL-PLANE-50`: credentialsRef API/provider/UI tests, gates, v1.2.9 deploy and live seeded-broker proposal verification.

## 2026-12-20 — Zava feedback 018 run status reconciliation (delivered, CP-T-153 / v1.2.8)

**Status after session:** delivered — API/UI run histories converge to Dagster outcomes

### Completed

- [x] Migration 0009 expands `ingestion_runs`/`transformation_runs` status checks to `triggered|running|success|failed`.
- [x] Added Dagster `runOrError` status lookup and fail-open reconciliation on run history list endpoints with versioned persistence and redacted failure text.
- [x] Updated OpenAPI v1.2.8, UI types, tests/D4/planning/evidence and redeployed the stack.
- [x] Live verified existing triggered run history converged to `success` from Dagster.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Evidence Added

- `EVD-CONTROL-PLANE-49`: run-status reconciliation tests, gates, v1.2.8 deploy and live convergence.

## 2026-12-20 — Zava feedback 017 report definitions, visuals/filters and query preview (delivered, CP-T-152 / v1.2.7)

**Status after session:** delivered — governed report definitions/validation and real BI panels

### Completed

- [x] Extended report contract/planner: Gold-only dataset binding, metrics/dimensions, panels/visuals, filters, refresh mapping, safe identifier/filter validation and query preview helper.
- [x] Dashboard/export desired state emits Grafana data panels targeting Cube SQL (`cube-sql`) plus governance panel and filter variables; question format generates/validates Cube SQL and Metabase cards.
- [x] Added `POST /api/v1/workspaces/{workspaceId}/reports/validate` with RBAC, audit and redacted errors.
- [x] Added report asset dialog fields for dataset, dimensions, metrics/measures, panels/visuals, filters and query preview validation.
- [x] Bumped version/OpenAPI/contract to **1.2.7**, tests/D4/planning/evidence updated and stack redeployed.
- [x] Live verified report validation and Zava Test 12.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Continue Zava acceptance Tests 13/14 and reporting deployment drill.

### Evidence Added

- `EVD-CONTROL-PLANE-48`: report contract/planner/adapter/API/UI tests, gates, v1.2.7 deploy and Zava Test 12 live verification.

## 2026-12-20 — Zava feedback 015 Silver/Gold transformation trigger (delivered, CP-T-151 / v1.2.6)

**Status after session:** delivered — Silver/Gold platform jobs triggerable from the UI with durable history

### Completed

- [x] Added migration 0008 `transformation_runs`, repository methods and `GET/POST /api/v1/workspaces/{workspaceId}/transformations`.
- [x] Mapped targets to platform jobs `zava_silver_transformation`/`zava_gold_transformation`, triggered via Dagster runner with RBAC/audit/redacted failure history.
- [x] Added Workspace **Transformations** dialog with Silver/Gold buttons, rationale and recent run history; API/types updated.
- [x] Bumped version/OpenAPI/contract to **1.2.6**, tests/D4/planning/evidence updated and stack redeployed.
- [x] Live verified Silver/Gold platform jobs from UI and Zava Test 09.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Continue Zava acceptance Tests 11–14.

### Evidence Added

- `EVD-CONTROL-PLANE-47`: transformation backend/UI tests, full gates, v1.2.6 deploy and Zava Test 09 live verification.

## 2026-12-20 — Zava feedback 012 broker authentication fix (delivered, CP-T-150 / v1.2.5)

**Status after session:** delivered — KeyVault broker calls authenticate with OIDC bearer token; source validation/discovery live

### Completed

- [x] Reproduced broker 401/503 root cause: `HttpSecretBrokerClient` constructed without `auth_token`.
- [x] Added `OidcClientCredentialsTokenSource` (cached token, no token/secret in errors/repr) and wired API + deployer broker clients; added deployer service-principal env to compose.
- [x] Source validation now distinguishes redacted broker-auth failure from missing secret; added unit tests for Authorization header, token caching, fail-closed missing credentials.
- [x] Bumped version/OpenAPI/contract to **1.2.5**, updated decisions/tasks/plan/EWP/execution/evidence and redeployed control-plane stack.
- [x] Verified live Zava Test 05 validation/discovery and Test 07 ingestion trigger (companion platform job fix in data-platform).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Resume Zava acceptance Tests 09–14.

### Evidence Added

- `EVD-CONTROL-PLANE-46`: broker auth unit tests, full pytest/UI/build/compose, D4 gates, live v1.2.5 deploy + Zava Test 05/07 verification.

## 2026-12-20 — Zava acceptance feedback fixes (delivered, CP-T-145–149 / v1.2.4)

**Status after session:** delivered — Zava feedback 004–011 fixed, v1.2.4 redeployed and live acceptance re-tested

### Completed

- [x] `CP-T-145`: Project description in create/edit dialog, `PUT /api/v1/projects/{projectId}` update route with RBAC/visibility tests, profile access-rule guidance and restrictive-profile warning; description shown in rail.
- [x] `CP-T-146`: Asset `layer` contract + migration 0007; full metadata/contract/trust and kind-specific configuration fields in shared create/edit form; Edit asset action; clean write payload stripping server fields for edits and canvas links (fixes HTTP 422); trust cards/asset details expose layer, source/quality/connection declarations; kind `*_ref` values require `secret://`.
- [x] `CP-T-147`: Governed source connections resource + migration 0007 with `secret://` reference only; validate/discover routes through KeyVault broker with redacted fail-closed errors and audit; UI Source connections dialog register/validate/discover tables.
- [x] `CP-T-148`: Pipeline ingestion triggers through Dagster GraphQL `launchRun` persisted in `ingestion_runs` with RBAC/audit/redaction; UI trigger dialog and run history; API compose receives Dagster GraphQL URL; pipeline form exposes orchestrator/job/schedule/engine/inputs/outputs.
- [x] `CP-T-149`: Task inbox auto-refresh (3s interval + focus/visibility) with visible refreshing state; deployment fetches gated by `deployment.read` eliminating builder 403 noise.
- [x] Bumped version/OpenAPI/contract to **1.2.4**, refreshed README, D4 decisions/tasks/plan/EWP/execution/evidence and data-platform version matrix.
- [x] Rebuilt/redeployed control-plane stack at v1.2.4 (`/health` 1.2.4, UI bundle `index-DJrjVdZu.js`) and verified live with Zava unit tests + Playwright Tests 01, 04, 05, 07, 08; noted harness issues in Zava Tests 02/03 and trust-gate block in Test 06 from pre-existing unobserved `zava-silver`.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Continue Zava acceptance tests (Test 09 onward) against v1.2.4; add Dagster run-status polling if needed.

### Evidence Added

- `EVD-CONTROL-PLANE-45`: red-first backend/UI tests, full pytest/Vitest/build/compose, D4 gates, live v1.2.4 deploy and Zava re-tests.

## 2026-12-20 — P0 OIDC callback login hook-order fix (delivered, CP-T-144 / v1.2.3)

**Status after session:** delivered — callback login transitions to the authenticated shell; live stack rebuilt at v1.2.3 and Zava Test 01 passes

### Completed

- [x] Read the `from-zava` channel report (`002-p0-login-blank-react-error-310.md`) and reproduced the hook-order failure with a red-first Vitest test mounting `/callback?code=...` from a logged-out state.
- [x] Moved the seven Git/promotion `useCallback` hooks above the `if (!sessionToken)` early return in `src/ui/src/App.tsx`; removed the comment's hex-like text so the theme colour-literal test stays strict.
- [x] Bumped control-plane version/OpenAPI/contract to **1.2.3**, updated README UI test count (136), planning/evidence and data-platform versions matrix.
- [x] Rebuilt/redeployed the control-plane compose stack (`scripts/control-plane-up.sh`): API and UI recreated at 1.2.3; `/health` reports version 1.2.3.
- [x] Verified live with Zava Playwright Test 01 (OIDC email/password login returns to authenticated shell, no page errors) and Zava unit tests (7/7).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Continue Zava acceptance tests against v1.2.3.

### Evidence Added

- `EVD-CONTROL-PLANE-44`: callback hook-order regression test, 136 UI tests, 207 backend tests, build, live v1.2.3 redeploy and Zava Test 01 pass.

## 2026-12-20 — D4 v2.14.0 tooling adoption (delivered, CP-T-143)

**Status after session:** delivered — control plane vendors D4 v2.14.0

### Completed

- [x] Refreshed vendored tools, schemas, skills and harness wrappers from upstream D4 v2.14.0; vendored `themes/anatomy.yaml` from the v2.12+ candidate with project `node_width: 340`.
- [x] Regenerated all L1/L2/L3 architecture outputs, SVG tabs and tickets; updated README/AGENTS/planning/evidence for v2.14.0.
- [x] Verification: D4 doctor/compile/determinism/tickets/contracts/policy/EWP/evidence/execution/linter, assurance/conformance, backend pytest, UI tests/build and compose config green; evidence hashes refreshed.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Track future D4 releases via upstream manifest/`d4_init.py --update`.

### Evidence Added

- `EVD-CONTROL-PLANE-42`: tooling/theme refresh and backend/UI/compose verification.
- `EVD-CONTROL-PLANE-43`: D4 gates and assurance/conformance on v2.14.0.

## 2026-12-20 — Domain-aligned control-plane package and documentation layout (delivered, CP-T-141 / v1.2.0)

**Status after session:** delivered — packages, imports, docs, generated architecture outputs and v1.2.0 release metadata updated

### Completed

- [x] Recorded `DEC-CP-027`, `CP-T-141`, `EWP-CONTROL-PLANE-23` / `RUN-CONTROL-PLANE-22` and updated the D4 system description; compiled and validated before moving code.

### Completed

- [x] Moved `src/control_plane/` into bounded-context packages: `core` (config/errors/bootstrap), `interfaces/api`, `identity`, `governance/{contracts,trust,workflow}`, `delivery/{deployer,git,platform}`, `persistence`, `observability`, `operations`, `secrets`; updated relative/absolute imports, pyproject package data, Dockerfile, Compose commands, scripts, tests and D4 `code_refs`.
- [x] Moved hand-written docs to `docs/domains/delivery/control-plane/` (index, architecture, operations/runbooks, security, standards); recompiled D4 render targets under the domain path; refreshed links and generated SVGs for six-format publication; added architecture render scripts.
- [x] Published the snapshot into the data-platform site via `scripts/docs/sync-control-plane-docs.py` with provenance manifest/`--check`; included decisions/planning context for links; docs MCP loads the control-plane sidecar and decisions.
- [x] Bumped control-plane version to `1.2.0` (pyproject, package, OpenAPI 1.2.0, D4 API contract, tests); updated README/AGENTS layout and verification counts.
- [x] Verification: 207 backend tests passed with PostgreSQL 16.9; 135 UI Vitest tests and TypeScript/Vite build passed; compose config valid; D4 doctor/compile/tickets/contracts/EWP/evidence/execution/linter green; central snapshot sync check passed.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Operate v1.2.0 from the domain-organized package layout and published control-plane architecture section; re-sync the central snapshot after future control-plane docs changes.

### Evidence Added

- `EVD-CONTROL-PLANE-40`: backend/UI tests, build, compose config and package-layout verification.
- `EVD-CONTROL-PLANE-41`: D4 gates, docs link/sync checks and v1.2.0 release bundle.

## 2026-12-20 — Phase E Git proposal client and UI-managed promotion (delivered, CP-T-140 / v1.1.0)

**Status after session:** delivered — control plane is a Git proposal client and governance/promotion UI; platform hosts the shared deployment engine

### Completed

- [x] D4-first (`DEC-CP-026` / `EWP-CONTROL-PLANE-22` / `RUN-CONTROL-PLANE-21`): sidecar `CMP-GITPROPOSALS`, `CMP-PROMOTION`, `CMP-PROMOTIONVIEW`, relationships `REL-API-FORGE-01`, `REL-API-DATAPLATFORM-03`, `REL-CANVAS-API-06/07`, `TM-22`, audit vocabulary, OpenAPI 1.1.0, plan/tasks/EWP updated and compiled before implementation.
- [x] Migration 0006/repository: project `deliveryMode` (`git-managed|ui-managed`), Forgejo/Gitea provider support, repository binding, `project_proposals`, `project_versions`, `project_promotions`, proposal/version/promotion records and updates; project GET and repository binding APIs with validation/audit.
- [x] Git proposals: real Forgejo/Gitea branch, commit and pull-request operations (plus GitHub/GitLab provider paths), base-commit optimistic concurrency (`base_commit_changed` 409, no force-push), manifest export/validation, commit pipeline status refresh, manifest drift (`in-sync|drifted|unknown`), secret-reference-only credentials and redacted audit.
- [x] UI-managed promotion: immutable project version snapshots with SHA-256; structural promotion diff; SoD approval/reject (`separation_of_duties_violation` 409); approval stores the version on the platform Deployment API, requests a plan, binds planHash and applies/rolls back through the platform API using the `svc-control-plane` service principal; platform outage marks promotions failed and returns 503; git-managed projects reject UI promotion.
- [x] UI: `GitView` added to navigation (repository binding, "Save and propose change", PR link/commit/pipeline status/drift table, UI-managed version creation and promotion diff/approval/reject controls); typed API client methods and types added; Vitest coverage for GitView.
- [x] Verification: control-plane 207 pytest tests passed with PostgreSQL 16.9; 135 UI Vitest tests and TypeScript/Vite build passed; live `scripts/control-plane-git-e2e.py` passed workflow 1 (control-plane UI proposal -> Forgejo PR/merge -> Woodpecker pipeline -> platform Deployment API -> `dev_git_e2e_ui.orders`), workflow 2 (IDE-style PR/merge -> pipeline -> `orders_v2`), workflow 3 (UI-managed v1 promoted develop->uat->production through platform API with approval, production rollback verified, cleanup); baseline database e2e and fail-closed smoke remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Residual infrastructure follow-ups: production branch protection/required checks, rootless/isolated Woodpecker runner, control-plane frontend CSP hardening and secret-manager rotation automation.

### Next Session

1. Operate v1.1.0 via Git/CI and platform Deployment API; no open Phase E tasks.

### Evidence Added

- `EVD-CONTROL-PLANE-37`: backend migration/provider/proposal/promotion tests and UI Vitest/build.
- `EVD-CONTROL-PLANE-38`: live dual-workflow Git/CI/platform promotion drill plus baseline regression drills.
- `EVD-CONTROL-PLANE-39`: OpenAPI 1.1.0/contracts/sidecar/D4 gates and release evidence.

## 2026-12-20 — Stage 8 operational hardening and v1.0.0 release readiness (CP-T-080)

**Status after session:** on-track — Stages 0–8 complete; v1.0.0 release ready

### Completed

- [x] `CP-T-080` (D4-first) — Recorded `DEC-CP-025`, added `TM-21`, extended the audit/observability contract and on-call/runbook/release-checklist docs, added sidecar `CMP-OPS` with `REL-API-DB-07`/`REL-API-API-07`, added `CONTRACT-CONTROL-PLANE-OPERATIONS` and `config/operations/operations.yaml`, bumped OpenAPI/package to 1.0.0, opened `EWP-CONTROL-PLANE-21` / `RUN-CONTROL-PLANE-20` and recompiled before implementation.
- [x] Readiness/SLO/worker observability: public `/ready` checks PostgreSQL, Flowable `/management/engine` and OIDC/JWKS (503 fail-closed with sanitized dependency status); `GET /api/v1/operations/status` requires `operations.read`, validates/serves owner/on-call, SLOs/alerts, readiness, worker heartbeats/staleness and recent operational actions; migration 0005 adds `operational_actions` and `worker_heartbeats`; deployer loop upserts safe heartbeats each poll.
- [x] Operations APIs and rotation: admin-only `operations.manage` break-glass activate/close, secret/key rotation record and backup/restore/chaos drill record endpoints reject inline secrets/secret-like metadata, audit `operations.*` events with references only and return RBAC/conflict validation; `GIT_WEBHOOK_SECRET_PREVIOUS` enables zero-downtime dual-secret Git webhook verification with old secret rejected once overlap is removed.
- [x] Recovery tooling/docs: `control_plane.operations.backup` creates custom-format dumps with libpq env credentials, manifest digest/size/schema versions/metadata counts, verifies integrity before restore and compares restored counts; runbooks cover on-call map, API, deployer, PostgreSQL backup/restore, Flowable, IdP/JWKS, adapters, rotation, break-glass and release checklist; `scripts/control-plane-release-bundle.py` generates the release evidence bundle.
- [x] Verification: 203 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; compose config valid; rebuilt stack reports API version 1.0.0 with `/health` and `/ready` healthy; live `scripts/control-plane-operations-e2e.py` verified readiness/SLO status/RBAC, audited break-glass and rotation, fresh deployer heartbeat, real pg_dump/pg_restore into a scratch DB with schema/count/audit-immutability verification, Flowable outage fail-closed 503 and recovery, audit trail/recent actions, and temporary artifact cleanup; baseline DB e2e, fail-closed smoke, Stage 7 target/cross-workspace and all Stage 6 adapter live drills remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Documented residual infrastructure risks: production backup encryption/WORM retention, Kubernetes namespace/network-policy execution, production secret-manager automation, in-flight Flowable major-upgrade playbook and browser CSP/rate-limiting.

### Next Session

1. No remaining control-plane roadmap stages; operate via `docs/domains/delivery/control-plane/operations/runbooks/` and alert route `platform-alerts`. Platform follow-ups remain in `data-platform` (deployment API/Git-CI testbed, collector alert provisioning, automated trust observation feed, production OpenBao/Dex hardening).

### Evidence Added

- `EVD-CONTROL-PLANE-34`: operations schema/readiness/SLO/backup/API/webhook rotation/worker tests and full backend/UI suites.
- `EVD-CONTROL-PLANE-35`: rebuilt v1.0.0 stack and live operations drill (backup/restore + Flowable chaos) plus all regression live drills.
- `EVD-CONTROL-PLANE-36`: OpenAPI 1.0.0/contracts/sidecar/docs gates, runbooks, release bundle and refreshed evidence hashes.

## 2026-12-20 — Stage 7 deployment targets, isolation hooks and cross-workspace approvals (CP-T-070)

**Status after session:** on-track — logical and physical deployment targets are enforced; Stage 7 complete

### Completed

- [x] `CP-T-070` (D4-first) — Recorded `DEC-CP-024`, added `TM-20`, extended the audit/observability contract, added sidecar target API component `CMP-TARGETS`/`REL-API-DB-06`, bumped OpenAPI/package 0.10.0, opened `EWP-CONTROL-PLANE-20` / `RUN-CONTROL-PLANE-19` and recompiled before implementation.
- [x] Migration 0004/repository/API: enriched `deployment_targets` (kind/region/capabilities/secret-ref credentials/health/quotas/network policy/version) and added `cross_workspace_link_requests`; admin target CRUD with validation/audit, target smoke validation (`logical`, Portainer `compose`, HTTP-health `kubernetes`/`managed`), workspace target pin/move with deployment permission and audit, and workspace creation target validation.
- [x] Engine: resolves workspace target (default logical local), fails closed on unhealthy/non-healthy physical target, missing asset-kind capabilities or `maxAssets` quota overrun, binds `deploymentTargetId` into deterministic plan hashes/plans and audit metadata, and preserves default behavior for unpinned workspaces.
- [x] Cross-workspace links: request/approve/reject APIs with project/asset access, separation-of-duties, rationale, classification rank checks and audit; repository rejects unapproved or under-classified cross-workspace links; planner treats approved external links as ordering dependencies only.
- [x] Verification: 194 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; compose config valid; D4 gates green; rebuilt stack reports API version 0.10.0 with API/UI/Flowable healthy and deployer running; live `scripts/control-plane-stage7-e2e.py` registered/smoke-tested a compose target, pinned a workspace, approved and applied a cross-workspace link, deployed and verified a Unity Catalog table through the pinned target, rolled it back and unpinned/removed target; baseline database e2e and fail-closed smoke remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Stage 8 operational hardening remains: SLO/alerts artifacts, backup/restore and chaos drills, secret/key rotation runbook checks, final release evidence bundle.

### Next Session

1. Stage 8 — operational hardening, drills and release readiness.

### Evidence Added

- `EVD-CONTROL-PLANE-31`: target schema/smoke/engine/API/cross-workspace tests, full suites, UI build and compose config.
- `EVD-CONTROL-PLANE-32`: rebuilt reference stack and live Stage 7 target/cross-workspace/pinned apply drill plus baseline e2e and fail-closed smoke.
- `EVD-CONTROL-PLANE-33`: OpenAPI 0.10.0 and D4 governance gates.

## 2026-12-20 — Stage 6.4–6.7 remaining adapters: web, pipeline, component, agent tool (CP-T-124–127)

**Status after session:** on-track — all eight asset kinds deploy through the governed lifecycle; Stage 6 complete

### Completed

- [x] `CP-T-124`–`127` (D4-first) — Recorded `DEC-CP-023`, added `TM-19`, extended observability contract, added four sidecar adapter components and eight relationships, bumped OpenAPI/package 0.9.0, opened `EWP-CONTROL-PLANE-19` / `RUN-CONTROL-PLANE-18` and recompiled before implementation.
- [x] Planner: deterministic desired state for `web_interface` (private/public Supabase bucket + governance manifest with route/authProfile/framework/sourcePath), `pipeline` (orchestrator/job/schedule/engine/inputs/outputs manifest with validation), `component` (runtime/image/command/replicas/control-plane labels) and `agent_tool` (read-only allow-listed contract with maxRows/timeout/allowedTables).
- [x] Adapters: `WebInterfaceAdapter` and `AgentToolAdapter` over shared Supabase Storage bucket/object convergence (404-on-400 handling, upsert, restore/delete, redacted errors); `PipelineAdapter` validating Dagster GraphQL jobs before storage convergence; `ComponentAdapter` through Portainer/Docker API with token auth, labelled containers, start/restart/replace/delete convergence and redacted errors.
- [x] Engine/worker: per-kind dispatch with `supabase_web`, `supabase_dagster_pipeline`, `portainer_component`, `supabase_agent_tool` adapter telemetry; worker wires Supabase/Dagster/Portainer environment settings; compose/env example updated (local secrets remain in gitignored `iac/.env`).
- [x] Verification: 189 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; compose config valid; D4 gates green; rebuilt stack reports API version 0.9.0 with API/UI/Flowable healthy and deployer running; live `scripts/control-plane-remaining-adapters-e2e.py` provisioned, verified and rolled back all four kinds against Supabase Storage, Dagster and Portainer; report, logging, stream, database and fail-closed live drills remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Stage 6 complete. Follow-ups: dynamic Dagster schedule materialization from pipeline manifests, runtime agent-tool registry consumption, per-component network/resource quotas, Flowable/local metadata reconciliation, logging collector reload/alert rules, and Stage 7 physical targets/Stage 8 operational hardening.

### Next Session

1. Stage 7 — deployment targets, physical isolation and multi-runtime.

### Evidence Added

- `EVD-CONTROL-PLANE-28`: remaining adapter planner/adapter/engine tests, full suites, UI build and compose config.
- `EVD-CONTROL-PLANE-29`: rebuilt reference stack and live Supabase/Dagster/Portainer remaining-adapter drill plus report/logging/stream/database/fail-closed regression drills.
- `EVD-CONTROL-PLANE-30`: OpenAPI 0.9.0 and D4 governance gates.

## 2026-12-20 — Stage 6.3 report adapter (CP-T-123)

**Status after session:** on-track — database, stream, logging and report assets deploy through the governed lifecycle

### Completed

- [x] `CP-T-123` (D4-first) — Recorded `DEC-CP-022`, added `TM-18`, extended the observability contract, report contract optional `query`, OpenAPI/package 0.8.0, sidecar report adapter component/relationships; opened `EWP-CONTROL-PLANE-18` / `RUN-CONTROL-PLANE-17` and recompiled before implementation.
- [x] Planner: deterministic report desired state for `dashboard`/`export` (Grafana dashboard UID/tags/description/text panel with semantic model, refresh schedule, audience, governance metadata) and `question` (Metabase card in Cube semantic layer requiring a bounded native query), with semantic model/schedule/audience/query validation.
- [x] Adapter: `ReportBiAdapter` with Grafana Basic/Bearer and Metabase session auth, Grafana dashboard and Metabase card observe/create/update/delete/restore, legacy and current MBQL stage query parsing, format-switch cleanup and fail-closed redacted errors.
- [x] Engine/worker: per-kind report dispatch with `grafana_metabase` adapter telemetry; worker wires report adapter from Grafana + Metabase env settings; compose/env example include Metabase URL/credentials placeholders.
- [x] Verification: 177 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; compose config valid; D4 gates green; rebuilt stack reports API version 0.8.0 with API/UI/Flowable healthy and deployer running; live `scripts/control-plane-report-e2e.py` verified dashboard + question create/apply/verify/rollback-delete and update/apply/verify/rollback-restore against Grafana and Metabase; logging, stream, database and fail-closed live drills remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Follow-ups: remaining Stage 6 adapters (web interface, pipeline, component, agent tool), Flowable/local metadata reconciliation, logging collector config reload/alert rules, Metabase collections/schedules, and Stage 7 physical targets.

### Next Session

1. Stage 6.4 web interface adapter, or another remaining asset adapter.

### Evidence Added

- `EVD-CONTROL-PLANE-25`: report planner/adapter/engine tests, full suites, UI build and compose config.
- `EVD-CONTROL-PLANE-26`: rebuilt reference stack and live Grafana/Metabase report e2e plus logging/stream/database/fail-closed regression drills.
- `EVD-CONTROL-PLANE-27`: OpenAPI 0.8.0 and D4 governance gates.

## 2026-12-20 — Stage 6.2 logging sink adapter (CP-T-122)

**Status after session:** on-track — database, stream and logging assets deploy through the governed lifecycle

### Completed

- [x] `CP-T-122` (D4-first) — Recorded `DEC-CP-021`, added `TM-17`, extended the observability contract, added sidecar logging adapter component/relationships, bumped OpenAPI/package 0.7.0, opened `EWP-CONTROL-PLANE-17` / `RUN-CONTROL-PLANE-16` and recompiled before implementation.
- [x] Planner: deterministic logging desired state mapping `platform.<signal>` datasets to `telemetry.live.<signal>` Kafka topics and `obs.<signal>` observability tables; retention parsing, classification filters validated and defaulted to the asset classification, redaction policy/alert-route defaults, deterministic Grafana dashboard UID/tags/description/text panel.
- [x] Adapter: `LoggingGrafanaAdapter` with injected Kafka admin boundary and Grafana HTTP API client; idempotent telemetry topic retention/cleanup ensure, Grafana folder lookup and dashboard create/update/delete/restore, Basic/Bearer auth from env settings only, fail-closed redacted errors.
- [x] Engine/worker: per-kind logging dispatch with `grafana_logging` adapter telemetry; worker wires Kafka + Grafana settings; compose/env example include Grafana URL/credentials/token placeholders.
- [x] Verification: 168 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; compose config valid; D4 gates green; rebuilt stack reports API version 0.7.0 with API/UI/Flowable healthy and deployer running; live `scripts/control-plane-logging-e2e.py` verified create/apply/verify/rollback-delete and update/apply/verify/rollback-restore against Kafka and Grafana; stream, database and fail-closed live drills remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Follow-ups: collector config-file reload/alert-rule provisioning/platform table DDL for logging sinks, remaining Stage 6 adapters (report, web interface, pipeline, component, agent tool), Flowable/local metadata reconciliation and Stage 7 physical targets.

### Next Session

1. Stage 6.3 report adapter (Grafana dashboard / Metabase question), or another remaining asset adapter.

### Evidence Added

- `EVD-CONTROL-PLANE-22`: logging planner/adapter/engine tests, full suites, UI build and compose config.
- `EVD-CONTROL-PLANE-23`: rebuilt reference stack and live Kafka/Grafana logging e2e plus stream/database/fail-closed regression drills.
- `EVD-CONTROL-PLANE-24`: OpenAPI 0.7.0 and D4 governance gates.

## 2026-12-20 — Stage 6.1 stream asset adapter (CP-T-121)

**Status after session:** on-track — database and stream assets plan/apply/rollback through the governed lifecycle

### Completed

- [x] `CP-T-121` (D4-first) — Recorded `DEC-CP-020`, added `TM-16`, extended the observability contract, stream contract schema optional payload `schema`, OpenAPI 0.6.0 and sidecar stream adapter component/relationships; opened `EWP-CONTROL-PLANE-16` / `RUN-CONTROL-PLANE-15` and recompiled before implementation.
- [x] Planner: deterministic stream desired state (topic partitions, parsed `retention` such as `7 days`, cleanup policy, schema subject defaulting to `<topic>-value`, draft-07 governed envelope or validated custom draft-07 payload schema, compatibility and governance metadata labels) plus mixed database/stream dependency-ordered plans; unsupported kinds still fail closed.
- [x] Adapter: `KafkaApicurioAdapter` with injected Kafka admin boundary (`KafkaPythonAdmin` over kafka-python) and Apicurio REST client; idempotent topic create/update/delete, partition-shrink rejection, schema create/update, metadata labels/name/description update, COMPATIBILITY rule create/update, rollback restore/delete and redacted fail-closed error mapping.
- [x] Engine/worker: per-kind adapter dispatch (`adapters` map), stream and database steps under product service principals with `kafka_apicurio` adapter telemetry, worker wiring from `KAFKA_BOOTSTRAP_SERVERS`/`APICURIO_REGISTRY_URL`, compose/env/requirements updates.
- [x] Verification: 161 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; compose config valid; D4 gates green; rebuilt stack reports API version 0.6.0 with API/UI/Flowable healthy and deployer running; live `scripts/control-plane-stream-e2e.py` verified create/apply/verify/rollback-delete and update/apply/verify/rollback-restore against Kafka and Apicurio; existing database e2e and fail-closed smoke remained green.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Follow-ups in the plan: remaining Stage 6 adapters (logging, report, web interface, pipeline, component, agent tool), Kafka SASL/OIDC and registry RBAC, Flowable/local metadata reconciliation, and Stage 7 physical targets.

### Next Session

1. Stage 6.2 logging sink adapter, or another remaining asset adapter.

### Evidence Added

- `EVD-CONTROL-PLANE-19`: stream planner/adapter/engine tests, full suites, UI build and compose config.
- `EVD-CONTROL-PLANE-20`: rebuilt reference stack and live Kafka/Apicurio stream e2e plus database/fail-closed regression drills.
- `EVD-CONTROL-PLANE-21`: OpenAPI 0.6.0, stream contract and D4 governance gates.

## 2026-12-20 — Phase 5.3 workflow integrity (CP-T-120)

**Status after session:** on-track — plan-bound approvals, scoped task controls, history APIs and CI/healthcheck fixes are live on the reference stack

### Completed

- [x] `CP-T-120` (D4-first) — Recorded `DEC-CP-019`, added `TM-15`, extended the observability contract and sidecar `plan_refs`, opened `EWP-CONTROL-PLANE-15` / `RUN-CONTROL-PLANE-14`, updated OpenAPI to 0.5.0 and recompiled before implementation.
- [x] Plan-first apply/rollback: the deployer builds and persists the deterministic plan/gate before starting Flowable with `planHash`, summary and gate facts in variables/metadata; approval completion records `planHash`; apply re-plans and fails closed on `plan_changed` or mismatched approval with no adapter writes.
- [x] Task controls: project/workspace + candidate-profile visibility, separation of duties at approval completion, rationale required for approve and reject, claim/unclaim endpoints (Flowable 8.0.0 assignee clearing via `PUT`), audit and local workflow-instance status updates.
- [x] History APIs: deployment approvals and workflow instance list/detail endpoints with deployment RBAC; UI TasksView shows plan hash/summary/gate facts and claim/release controls; DeploymentsView prefers persisted approvals from the API.
- [x] Migration 0003 adds deployment initiator/executed-as kinds, approval `plan_hash` and `workflow_instances_deployment_idx`; worker/API wire the workflow service into the deployment engine.
- [x] Reliability: shared image no longer has the API healthcheck (deployer container is healthy and not false-unhealthy), Flowable compose healthcheck added, and CI runs `npm ci`/`npm test`/`npm run build` plus compose config validation.
- [x] Verification: 151 pytest tests passed with PostgreSQL 16.9; 133 UI Vitest tests and TypeScript/Vite build passed; D4 doctor/compile/contracts/EWP/evidence/execution/assurance/conformance/linter gates passed; rebuilt stack reports version 0.5.0 with API/UI/Flowable healthy and deployer running; live `scripts/control-plane-e2e.py` drill passed including plan facts, claim/unclaim, approvals/history, apply and rollback; `scripts/control-plane-fail-closed-smoke.py` verified live self-approval 409 and stale-plan `plan_changed` with no table creation.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Follow-ups in the plan: Flowable/local metadata reconciliation, Stage 6 adapters and Stage 7 physical targets.

### Next Session

1. Stage 6 adapters, or reconciliation hardening for workflow instances and audit/OTel retention.

### Evidence Added

- `EVD-CONTROL-PLANE-16`: backend/UI suites, build and compose checks.
- `EVD-CONTROL-PLANE-17`: live reference rebuild, flowable/deployer health, e2e drill and fail-closed smoke.
- `EVD-CONTROL-PLANE-18`: OpenAPI 0.5.0 and D4 governance gates.

## 2026-12-19 — Deploy the redesigned control-plane UI to the reference stack

**Status after session:** on-track — the redesign is live on the reference stack

### Completed

- [x] Opened `EWP-CONTROL-PLANE-14` and `RUN-CONTROL-PLANE-13` with the platform team's approval (`APR-CONTROL-PLANE-01`) before the action.
- [x] Rebuilt the `data-platform-control-plane-ui` image from the committed P0–P4 sources and recreated only the `ui` service; the container is healthy on `http://127.0.0.1:8101/`.
- [x] The one-shot bootstrap dependency ran and exited 0 with no migrations; the API, database, workflow and deployer containers were not recreated.
- [x] Browser smoke check on the deployed origin: OIDC login, the five sections, the command palette and the single primary rail action, with no page errors (`docs/evidence/ui-theme/deploy-8101-workspace.jpg`).

### In Progress

- None.

### Blocked / Decisions Needed

- None. The deployer container still reports unhealthy; that is pre-existing and unrelated to the UI.

### Next Session

1. Stage 6 adapters, or a design-guide update for the layout and component sections.

### Evidence Added

- `EVD-CONTROL-PLANE-15`: image ids, container status and the deployed smoke check.

## 2026-12-19 — Responsive rules, keyboard shortcuts and state polish (P4)

**Status after session:** on-track — the DIKW redesign (P0–P4) is complete

### Completed

- [x] `CP-T-110` (D4-first) — Recorded `DEC-CP-018`, aligned the UX design §8–§9, extended `CMP-SHELL` in the sidecar, opened `EWP-CONTROL-PLANE-13` and recompiled before the UI change.
- [x] Responsive shell: the rail becomes a bottom sheet under 900 px (one rail instance, primary action always visible, toggle for the insight and the other actions), navigation collapses to glyphs with accessible names, tables keep a sticky first column, and the project/workspace switchers stay reachable; the top bar no longer widens the layout.
- [x] Keyboard and focus: `/` focuses the table search, the palette and dialogs trap Tab, dialogs return focus to the trigger and no longer steal focus when the parent re-renders.
- [x] States: skeleton rows with a screen-reader status while loading, an auto-dismissed success notice, dimmed canvas while loading; `prefers-reduced-motion` disables transitions and animations (verified in the browser).
- [x] Contrast: a test computes the WCAG ratio of every coloured text pair in the three themes. The specification tokens stay verbatim; status, insight, data, action and muted text use derived foregrounds and the primary button an 80 % action mix, which lifts the default theme from 2.8–4.0:1 to at least 4.6:1.
- [x] Decision trail: the operate views read the largest audit window the API allows (200 events) and say so, so approvals do not fall out of view as the audit tail grows.
- [x] Verification: 128 UI Vitest tests, the TypeScript/Vite build and 135 pytest tests pass; visual check at 1440, 1024 and 820 px and with reduced motion (`docs/evidence/ui-theme/p4-*.jpg`).

### In Progress

- None.

### Blocked / Decisions Needed

- None. The design guide's layout and component sections beyond §5 are still unwritten; the layout follows `docs/planning/alembic-ux-design.md` (`DEC-CP-016`).

### Next Session

1. Rebuild and redeploy the `control-plane-ui` container when a deploy window is agreed; the running container still serves the previous build.
2. Stage 6 adapters, or a design-guide update for the layout and component sections.

### Evidence Added

- `EVD-CONTROL-PLANE-14`: polish tests, contrast computation, build, backend suite and the three-width visual check.

## 2026-12-19 — Deployments, Tasks and Access views (P3)

**Status after session:** on-track

### Completed

- [x] `CP-T-109` (D4-first) — Recorded `DEC-CP-017`, aligned the UX design §7.3–7.5, pointed `CMP-DEPLOYVIEW` and `CMP-ACCESSVIEW` at the new views, opened `EWP-CONTROL-PLANE-12` and recompiled before the UI change.
- [x] `DeploymentsView`: the selected deployment drives the context header and the lifecycle rail, a compact history table with row selection, the plan with steps, gate verdict and provenance facts, and the approvals (waiting from tasks, decided from audit events).
- [x] `TasksView`: inbox with selection, task detail with the fields the API returns, approve/reject with the rationale rules and inline error reporting, and the recent-decision trail from `workflow.task.completed` audit events.
- [x] `AccessView`: principal card, project profiles with permission chips, product service-principal table and the audit tail; registration and teardown are rail actions that open dialogs.
- [x] Rail: request plan/apply/rollback open a rationale dialog; one primary per context; denied or blocked actions stay visible with the reason; the insight follows the selected deployment, the inbox or the principal.
- [x] Lifecycle rule: approval is read from the decision trail when the workflow API no longer returns the task; a rejected decision or a failed apply keeps its error tone on the pending stage.
- [x] Superseded `DeploymentPreview`, `TaskInbox` and `AccessView` components removed with their behaviour covered by the view suites.
- [x] Verification: 111 UI Vitest tests, the TypeScript/Vite build and 135 pytest tests pass; visual check in three themes for the approver, deployer and builder personas (`docs/evidence/ui-theme/p3-*.jpg`).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. `CP-T-110` Responsive rules, keyboard shortcuts, reduced motion and state polish.

### Evidence Added

- `EVD-CONTROL-PLANE-13`: operate-view tests, build, backend suite and the persona visual check.

## 2026-12-19 — Workspace and Catalog views (P2)

**Status after session:** on-track

### Completed

- [x] `CP-T-108` (D4-first) — Opened `EWP-CONTROL-PLANE-11`, pointed `CMP-CATALOGVIEW` at the new view and extended `CMP-CANVAS` in the sidecar, then recompiled before verification.
- [x] `WorkspaceView`: the selected asset drives the context header, the distillation rail, the status pill and the detail panel (facts plus declared links); canvas nodes report selection and the canvas creates real asset drafts.
- [x] `CatalogView`: product list with selection and search, trust card with the four-cell status matrix (trust, freshness, quality, health) and information tables for facts, lineage, Git/deployment provenance, access and support.
- [x] Rail: the insight follows the selected asset or product; `Record observation` appears only with `trust.read`; the workspace keeps `Add asset` as the single primary action and the catalog makes `Record observation` the primary.
- [x] `describeCard` added so a catalog product without a loaded asset definition still gets a factual insight; the superseded `CatalogTrustCard` component and its suite were removed.
- [x] Verification: 89 UI Vitest tests, the TypeScript/Vite build and 135 pytest tests pass; three-theme visual check of the workspace and catalog views (`docs/evidence/ui-theme/p2-*.jpg`).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. `CP-T-109` Deployments (lifecycle rail, compact history, plan and gate verdict, approvals), Tasks and Access views.
2. `CP-T-110` Responsive rules, shortcuts, reduced motion and state polish.

### Evidence Added

- `EVD-CONTROL-PLANE-12`: view tests, build, backend suite and the three-theme visual check.

## 2026-12-19 — DIKW application shell, distillation rail and command palette (P1)

**Status after session:** on-track

### Completed

- [x] `CP-T-107` (D4-first) — Modelled `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL` and `REL-CANVAS-SHELL-01` in the sidecar, recorded `DEC-CP-016`, opened `EWP-CONTROL-PLANE-10` and recompiled before the UI change.
- [x] Shell components: `AppShell`, `TopBar` (breadcrumb switchers, palette trigger, environment, task bell, identity), `NavRail` (Author / Operate groups, task badge, theme menu), `ActionRail` (insight, one primary action, facts), `ContextHeader` with `DikwRail`, `Dialog` and `LoginScreen`.
- [x] Distillation and insight model: `model/dikw.ts` derives asset and deployment stages only from API facts (no signal means pending, never complete); `model/insight.ts` writes plain-English summaries that name weak or missing signals and never invent a confidence value; `model/status.ts` maps status words to tones.
- [x] `CommandPalette` (`Cmd+K` / `Ctrl+K`): navigation with `g` shortcuts, datasets from the workspace, actions and themes; arrow keys, Enter and Escape.
- [x] Application integration: the selector panel and inline creation forms are gone; project, workspace and asset creation moved into dialogs; the rail carries the contextual actions.
- [x] Verification: 83 UI Vitest tests (including an App integration suite with a mocked API and OIDC client), the TypeScript/Vite build and 135 pytest tests pass; three-theme visual check of the shell, palette and dialogs (`docs/evidence/ui-theme/p1-*.jpg`).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. `CP-T-108` Workspace and Catalog views (asset selection, distillation rail on the asset header, trust card with the status matrix and insight).
2. `CP-T-109` Deployments, Tasks and Access views.

### Evidence Added

- `EVD-CONTROL-PLANE-11`: shell, palette and dialog tests, build, backend suite and the three-theme visual check.

## 2026-12-19 — Token and theme-layer migration to the revised design system (P0)

**Status after session:** on-track

### Completed

- [x] `CP-T-106` (D4-first) — Recorded the product decisions in `DEC-CP-015` (revised specification authoritative, no operating-system fallback, derived status backgrounds, insight-face scope, bundled Geist Sans, `getTheme`/`setTheme`), marked the earlier theme specification superseded, opened `EWP-CONTROL-PLANE-09`, then implemented test-first.
- [x] `themes.css` rewritten on the revised token set: shared base tokens (fonts, radii, spacing, row heights, transition) and the three themes with `--bg-surface-subtle`, `--border-default`, `--dikw-action-fg`, `--status-ok/warn/error` and `--grid-dot-color`; the retired names are gone.
- [x] `styles.css` migrated: new names, derived status backgrounds, spacing scale, `.canvas-dot-grid` on the topology canvas instead of the library background, tabular numerals on metrics, tables and code, and `.cp-insight` as the only user of the insight face.
- [x] `theme.ts` exposes `ALEMBIC_THEMES`, `getTheme()` and `setTheme()`; the zero-flash inline script in `index.html` applies the stored theme before the stylesheets render; Geist Sans is bundled.
- [x] Fixed a regression the migration exposed: with the tighter node metrics the canvas zoomed in until the edge label was hidden behind a node. Column spacing is now 360 px and `fitView` is capped at zoom 1, both covered by tests.
- [x] Verification: 44 UI Vitest tests, the TypeScript/Vite build and 135 pytest tests pass; three-theme visual check of the preview build (`docs/evidence/ui-theme/p0-*.jpg`).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. `CP-T-107` app shell, DIKW rail and command palette.
2. `CP-T-108` Workspace and Catalog views.

### Evidence Added

- `EVD-CONTROL-PLANE-10`: token migration tests, build, backend suite and the three-theme visual check.

## 2026-12-19 — UX design for the revised design system

**Status after session:** on-track

### Completed

- [x] `CP-T-105` — Reviewed `docs/planning/alembic-design-system-specification.md` against the implemented theme layer: token renames (`--bg-surface-subtle`, `--border-default`, `--status-ok/warn/error`, `--dikw-action-fg`, `--font-insight`, `--grid-dot-color`), new scale tokens, zero-flash initialisation, the removal of the `prefers-color-scheme` fallback, the DIKW layout rules, the 4-stage rail, the single action accent rule and the `Cmd+K` palette requirement.
- [x] Wrote `docs/planning/alembic-ux-design.md`: review and conflicts, principles, information architecture, app shell, DIKW mapping, component specs, five screen specs, keyboard and accessibility, responsive rules, token migration, phased implementation plan and open questions.
- [x] Built a static prototype (`docs/planning/ux-prototype/index.html`) with the app shell, the five views, the command palette and the three themes, plus eight screenshots.

### In Progress

- None.

### Blocked / Decisions Needed

- Open questions in the design document: dark first visit (`prefers-color-scheme`), whether to mark the earlier theme specification superseded, whether to keep the prototype in the repository, and the phase order.

### Next Session

1. `CP-T-106` token and theme-layer migration once the open questions are answered.
2. `CP-T-107` app shell, DIKW rail and command palette.

### Evidence Added

- `EVD-CONTROL-PLANE-09`: design review and prototype verification (three themes, five views, command palette).

## 2026-12-19 — Alembic design-system theme layer and canvas UI restyle

**Status after session:** on-track

### Completed

- [x] `CP-T-100` (D4-first) — Modelled the theme layer in the sidecar (`SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME`, `REL-CANVAS-THEME-01`), recorded `DEC-CP-015`, added `EWP-CONTROL-PLANE-07` and recompiled before writing UI code.
- [x] Token layer: `src/ui/src/styles/themes.css` carries the specification's three themes verbatim (`optical-prism`, `mission-control`, `architectural-atelier`); `theme.ts` resolves, applies and persists `data-theme` (`alembic-theme`, `prefers-color-scheme` fallback) and `ThemeSwitcher` is wired into the login card and the top bar.
- [x] Restyle: `styles.css` consumes tokens only (a test fails on any colour literal outside `themes.css`), the DIKW accents are applied (action accent for primary actions and alerts, insight accent for selection and focus, muted monospace data layer), numeric content uses tabular numerals, the React Flow canvas variables map to tokens, and the specification fonts are bundled with `@fontsource`.
- [x] Fixed a real defect found in the visual check: canvas nodes rendered as empty boxes because the `asset` node type had no renderer. `AssetNode` (name, kind chip, mono id, owner, handles) is registered with `nodeTypes`, covered by tests first.
- [x] Tests and verification: 38 UI Vitest tests, TypeScript/Vite build and 135 pytest tests green; every view inspected in the three themes against a local preview build on `127.0.0.1:5173` after the reference e2e drill (`--keep`) populated a project; evidence under `docs/evidence/ui-theme/`.

### In Progress

- None.

### Blocked / Decisions Needed

- The design-system specification stops mid-sentence at section 5, so layout hierarchy and the DIKW signature components are not implemented.
- The running `control-plane-ui` container still serves the previous build; serving the new UI on `127.0.0.1:8101` needs an image rebuild and restart (a deploy action).

### Next Session

1. Rebuild and restart the UI container, then re-run the three-theme check on `127.0.0.1:8101`.
2. Implement the layout hierarchy and DIKW components once the specification sections exist.
3. Stage 6 remaining asset adapters (`CP-T-060`), Stage 7 physical targets (`CP-T-070`), Stage 8 hardening (`CP-T-080`).

### Evidence Added

- `EVD-CONTROL-PLANE-07`: UI and backend test suites plus the production build.
- `EVD-CONTROL-PLANE-08`: three-theme visual verification of every view and the reference e2e drill.

## 2026-12-19 — D4 v2.11.0 upgrade, Alembic display-name rename and anatomy theme

**Status after session:** on-track

### Completed

- [x] `CP-T-095` — Vendored the D4 v2.11.0 compiler, linter and schema (`tools/`, `d4_linter.py`, `schema/`); updated the version references in `AGENTS.md`, `README.md` and the coding standards.
- [x] Renamed the product to Alembic in display names only: sidecar `system.name` and the data-platform external, hand-written docs (README, overview, decisions, plan, standards), OpenAPI/API title, UI document title and login/header text. Traceability IDs, repository names and infrastructure identifiers are unchanged; no test asserted the old names.
- [x] Adopted the D4 v2.11 anatomy candidate as the project theme (`themes/anatomy.yaml`: white class cards on a tinted canvas, reader-first left-aligned anatomy, chip edge labels, muted slate connectors) with `node_width: 340` for long IDs and `node_height: 120` so wrapped stereotype/standards lines fit; `d4.config.yaml` points at it.
- [x] Regenerated all 36 artifacts and tickets; `compile-all --check` 36 fresh, determinism 36 OK, linter 0 errors / 9 warnings (the two `D4-L058` vertical-fit warnings from the first anatomy compile are resolved by the node height), doctor ok, policy/contracts/agents/runtime 0 errors, 135 pytest and 21 UI Vitest tests green.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Apply the same D4 v2.11.0 upgrade, Alembic rename and anatomy theme to the data-platform repository.
2. Control-plane UI theme layer and restyle against `docs/planning/alembic-design-system-theme-specification.md` (sections 1–4 are complete; section 5 onward is still missing).
3. Stage 6 remaining asset adapters (`CP-T-060`), Stage 7 physical targets (`CP-T-070`), Stage 8 hardening (`CP-T-080`).

### Evidence Added

- `EVD-CONTROL-PLANE-06`: D4 v2.11.0 upgrade, rename and anatomy theme verification (compile freshness, determinism, linter, policy/contracts/agents/runtime, pytest, UI tests).

## 2026-12-19 — v0.4.1 browser login fix: API CORS allowlist and OIDC token backchannel

**Status after session:** on-track

### Completed

- [x] `CP-T-091` — Diagnosed browser login `NetworkError` as missing CORS headers on Dex `/token` and control-plane API. Added explicit FastAPI CORS middleware configured by `CORS_ALLOWED_ORIGINS` (default reference UI origins 8101/5173, no wildcard credentials, Authorization/Content-Type/If-Match/X-Correlation-ID/ETag exposure) and a public `POST /api/v1/auth/oidc/token` backchannel that exchanges the public-client PKCE code+verifier+redirectUri server-side at Dex, returns only minimal OAuth fields with `no-store`, validates/rejects extra/short/invalid fields, fails closed on IdP errors and never audits/logs verifiers or tokens.
- [x] Updated UI OIDC client to use configurable `tokenEndpoint` (defaulting to the API backchannel in runtime config/public config.js) with JSON exchange while preserving direct token-endpoint support for tests/deployments; updated loadConfig/public config/compose env and OpenAPI 0.4.1 (`/api/v1/auth/oidc/token`, request/response schemas, auth tag), `DEC-CP-014`, README, sidecar plan_refs, views/tickets, planning EWP/execution/evidence.
- [x] Added focused tests: CORS preflight and response allow/deny, token backchannel success/validation/failure/redaction/no-extra-fields, UI tokenEndpoint JSON exchange; full suite 135 pytest + 21 Vitest/build green; live browser-style PKCE exchange through the API backchannel and CORS preflight/authenticated API call verified against the rebuilt stack (`version 0.4.1`).

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Stage 6 remaining asset adapters (`CP-T-060`), Stage 7 physical targets (`CP-T-070`), Stage 8 hardening (`CP-T-080`).
2. Platform follow-ups: automated trust observation feed, control-plane OTLP dashboards, production IdP/OpenBao hardening.

### Evidence Added

- `EVD-CONTROL-PLANE-05`: 135 pytest tests passed with PostgreSQL 16.9; 21 UI Vitest tests and tsc/Vite build passed; live CORS preflight (allowed origin 8101, denied evil origin), API token backchannel PKCE exchange through Dex, authenticated API call with CORS header and health version 0.4.1; D4 checks refreshed.

## 2026-12-19 — Base working control plane: UI, service-principal API, bootstrap, live UC/Flowable drill and rollback

**Status after session:** on-track

### Completed

- [x] `CP-T-050` — Completed the React/TypeScript/Vite SPA under `src/ui/`: App shell with OIDC Authorization Code + PKCE login/callback/logout, project/workspace/service-principal/asset authoring, workspace canvas wiring, catalog trust cards, deployment history/plan/apply/rollback preview, approval task inbox with rationale enforcement, access/principal/audit views, trust observations, RBAC-aware states and production Docker/nginx build. Fixed model/client typing and added lifecycle API client tests.
- [x] `CP-T-042` (live drill portion) — Verified Flowable Open Source 8.0.0 live in compose: bootstrap deployed versioned BPMN definitions through the live REST context path, human approval tasks completed through the control-plane API with candidate profile mapping, external deployment-apply tasks completed by the deployer, and rollback outcomes preserved (`rolled_back` rather than overwritten as `applied`).
- [x] `CP-T-090` — Delivered the base working local reference: service-principal registration/list, workspace deployment history and project teardown API with RBAC/audit/OpenAPI 0.4.0; `control_plane.core.bootstrap` migrations/profile sync/bundled workflow bootstrap; compose wiring for UI/API/deployer/PostgreSQL/Flowable/bootstrap on the shared `data-platform_default` network; `UnityCatalogAdapter` UC token exchange, Iceberg REST namespace/table create/update/delete, normalized owner/properties/grants and rollback cleanup; idempotent external-task handling and service-principal JWT subject mapping; repeatable `scripts/control-plane-e2e.py`, `scripts/control-plane-up.sh` and `scripts/control-plane-down.sh`.
- [x] Live local reference drill against platform Dex + Flowable + Unity Catalog passed end to end: created project/workspace/service principals and two linked governed database assets, recorded trust observations, planned (2 creates, deterministic hash, gate allowed), applied with approver task (executed as `product-orders-runtime`), verified created `platform.cp_e2e_orders.raw_trips` / `platform.cp_e2e_orders.orders` governance properties and runtime SELECT grants, recorded post-deploy trust observation/card (`trusted`/`fresh`), rolled back with approver task, verified UC tables 404 and empty namespace removed, then deleted project metadata. Also verified the browser-style OIDC Authorization Code + PKCE login flow through Dex, the UI callback and API authentication.
- [x] Bumped control-plane API/package/contracts to v0.4.0 / OpenAPI 0.4.0; refreshed D4 sidecar/views/tickets and planning/evidence/execution artifacts; UI production build tested.

### In Progress

- None.

### Blocked / Decisions Needed

- None. Remaining control-plane stages: Stage 6 (`CP-T-060`) remaining asset adapters, Stage 7 (`CP-T-070`) physical targets, Stage 8 (`CP-T-080`) hardening/release evidence.

### Next Session

1. Stage 6 (`CP-T-060`) remaining asset adapters following the verified database adapter plan/apply/rollback contract.
2. Stage 7 physical deployment targets and isolation; Stage 8 operational hardening (backup/restore, rotation, SLOs, runbooks, release evidence).
3. Platform follow-ups: automated read-only trust/lineage observation feed, control-plane OTLP dashboards/alerts, Dex production federation design and OpenBao production hardening.

### Evidence Added

- `EVD-CONTROL-PLANE-04`: 128 control-plane pytest tests passed with PostgreSQL 16.9; 20 UI Vitest tests passed; tsc/Vite production build succeeded; live `scripts/control-plane-e2e.py` drill passed (`E2E-OK` plan hash `08b65a84bd9ed827541d34b529047f7af74067ae0554fbc269e9d9b6c891f03e`, apply `dep-37e4867e9bc14814`, rollback `dep-573dfa7158f840cf`); browser-style Dex PKCE login/API authentication verified; D4 compile/determinism/tickets/contracts/agents/runtime/EWP/evidence/execution/assure/conformance/linter checks refreshed.


## 2026-12-19 — Stage 3 kind contracts, Stage 4 deployment engine/UC adapter and keyvault broker boundary

**Status after session:** on-track

### Completed

- [x] `CP-T-030` — Eight kind-specific asset JSON Schemas (`contracts/kinds/*.schema.json`) with strict configuration validation and `*_ref` credential-reference allowance; valid/invalid fixtures per kind; semantic ownership/contract/profile/principal/freshness checks; manifest/API profile validation; strengthened publish/deploy gates for compatibility none and deprecated/retired deploys; `d4.contracts.yaml` updated (asset 0.2.0 + 8 kind contracts) and OpenAPI 0.3.0.
- [x] `CP-T-040` — Durable PostgreSQL deployment job schema/migration (leases/retry/approval release/failure), repository plan/action/approval methods, deterministic dependency-ordered planner, trust/separation-of-duty policy gates, product service-principal token broker, Unity Catalog/Iceberg REST adapter with idempotent observe/converge/rollback, apply/rollback engine with per-step audit/telemetry, deployer worker CLI, compose deployer service, API plan endpoint and workflow approval/release integration.
- [x] Secret/keyvault boundary — provider-neutral `HttpSecretBrokerClient` (`secret_broker/broker.py`) with traversal-safe `secret://` references, fail-closed broker errors and no secret leakage; Git provider and service-principal broker resolve credentials through broker when configured; DEC-CP-012 and threat/observability updates require OpenBao behind the platform keyvault broker provider adapter (swappable, no direct OpenBao access).
- [x] D4-first rule added to AGENTS.md and coding standards for both repositories; D4 sidecar activated `CNT-DEPLOYER` + all deployer components, `CNT-API.CMP-POLICY` and deployer/API relationships with annotations, plan_refs and code_refs.
- [x] D4 v2.9.0 adopted for control-plane in the prior committed increment (see entry below): budget-aware placement, reader sizing, name-first HTML-table page template + legend hooks, refreshed vendored tooling/schema/scripts/skills.

### In Progress

- [ ] `CP-T-042` remainder — live Flowable 8.0.0 container smoke/drill and React task inbox/workflow timeline (`CP-T-050`).

### Blocked / Decisions Needed

- None. Platform-side `data-platform` now implements the provider-neutral keyvault broker API/sidecar (`CNT-KEYVAULT`, OpenBao 2.7.4 backend behind broker; DEC-DP-030); production OpenBao hardening and control-plane React/deployment target work remain next increments.

### Next Session

1. Build React/TypeScript canvas, trust-card, task inbox/workflow timeline and deployment preview UI (`CP-T-050`) with OIDC PKCE/typed OpenAPI client/RBAC-aware tests.
2. Live Flowable 8.0.0 + PostgreSQL + keyvault broker compose smoke/drill and evidence (`CP-T-042` remainder).
3. Stage 6 (`CP-T-060`) remaining asset adapters; Stage 7 physical deployment targets (`CP-T-070`); Stage 8 operational hardening (`CP-T-080`).
4. Coordinate data-platform D4 v2.9.0 adoption if not yet applied and platform-side OIDC group claims/product principals/OpenBao hardening follow-ups.

### Evidence Added

- `pytest -q`: 118 passed with PostgreSQL 16.9 test container (kind contracts, PostgreSQL repository/migrations, deployment engine/planner/policy/adapter/spbroker/worker, secrets broker, API security/concurrency, Git/Flowable suites).
- D4 compile/determinism/tickets/policy/contracts/agents/runtime/EWP/evidence/execution/assure/conformance/linter checks executed after D4-first sidecar/docs update and recorded in the refreshed evidence bundle.


## 2026-12-19 — D4 v2.9.0 upgrade check

**Status after session:** on-track

### Completed

- [x] Checked upstream `PaulKirwan/d4-docs` tags and found v2.9.0 available (includes v2.6.1 placement safeguard, v2.7.0 budget-aware sizing, v2.8.0 name-first HTML-table page template with legend/CSS hooks and v2.9.0 budget-aware label placement); read from-d4 messages 041-044.
- [x] Upgraded vendored D4 tooling/schema/scripts/skills to v2.9.0; updated README, AGENTS, plan, standards and sidecar standards version and recompiled architecture documentation pages.
- [x] Re-ran compile/determinism/tickets/policy/contracts/agents/runtime/EWP/evidence/execution/assure/conformance/linter and pytest checks.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Implement Stage 3 `CP-T-030` kind-specific asset contracts/trust validation and update OpenAPI/schema/D4 evidence.
2. Implement Stage 4 `CP-T-040` deployment engine, database adapter and rollback.
3. Coordinate data-platform D4 v2.9.0 adoption and platform-side OIDC/OTLP/UC follow-ups; keep both repos committed/pushed.

### Evidence Added

- D4 v2.9.0 tooling upgrade and deterministic regenerated artifacts; pytest remains green.


## 2026-12-19 — Control-plane Stage 2 substrate, trust catalog, Git sync, Flowable integration and governance baseline

**Status after session:** on-track

### Completed

- [x] `CP-T-001` — Threat model (`docs/domains/delivery/control-plane/security/threat-model.md`) covering token theft/replay, spoofed Git webhooks, confused deputy, trust-card staleness, partial apply, secret leakage, RBAC escalation, BPMN/manifest abuse, audit tamper and telemetry leakage; observability/audit contract (`docs/domains/delivery/control-plane/operations/observability-audit-contract.md`) with event fields, redaction, OTLP metrics/traces, SLOs, retention and fail-open/closed rules; linked from architecture overview, plan and docs index.
- [x] `CP-T-003` — EWP/evidence/execution baseline (`docs/planning/control-plane.*.yaml`) and CI `d4 assure` + `conformance` gate against a compose-derived runtime snapshot; Stage 0 governance review recorded.
- [x] `CP-T-020` — Versioned PostgreSQL schema with forward/rollback migrations, checksum guard and migration CLI under `src/control_plane/persistence/`; projects/workspaces/assets/links/profiles/principals/deployments/trust snapshots/git syncs/workflow correlation tables; optimistic versioning; append-only audit trigger; integration tests.
- [x] `CP-T-021` — Governed project/workspace/asset graph API with RBAC and optimistic concurrency; JSON Schema asset/trust/manifest validation with graph and inline-secret rejection; trust snapshot ingestion with redaction/source timestamps; catalog search and product trust cards with explicit fresh/stale/unknown, passing/failing/unknown and healthy/degraded/unhealthy/unknown statuses, profile visibility and fail-closed publish/deploy gates; OpenAPI contract updated to 0.2.0.
- [x] `CP-T-022` — Git provider REST adapter, manifest sync pinned to 40-char commit SHA with transactional provenance import, signed HMAC-SHA256 webhooks with delivery replay rejection and registered connections, and validated canvas manifest export to reviewable pull requests with environment-only credentials.
- [x] `CP-T-042` (engine integration portion) — Approved BPMN subset validator, versioned `deployment-approval` and `asset-lifecycle` BPMN definitions, Flowable Open Source 8.0.0 REST/external-worker adapter, workflow service with correlation/audit/rationale/fail-closed outage behaviour, API endpoints for definitions/tasks/completion, pinned compose stack and stateful REST-contract integration tests.
- [x] Restructured application code into focused `src/control_plane/` subpackages: `api`, `core`, `identity`, `observability`, `contracts`, `domain`, `persistence`, `workflow`, `git` (updated tests, docs, D4 code refs and annotations).
- [x] D4 sidecar activated Stage 2 containers/components/relationships with plan_refs/code_refs and annotations; compiled architecture views, regenerated tickets and runtime snapshot.

### In Progress

- [ ] `CP-T-042` — live Flowable 8.0.0 container smoke/drill against reference compose and React task inbox/workflow timeline UI (UI tracked with `CP-T-050`).

### Blocked / Decisions Needed

- None. Cross-project platform-side OIDC group claims/product principals, OTLP dashboards and UC/trust observation adapter remain `data-platform` follow-ups under `DEC-DP-029`.

### Next Session

1. Complete Stage 3 (`CP-T-030`): kind-specific asset schemas/fixtures and publish/deploy gate coverage across all asset kinds; run contracts compatibility checks.
2. Complete live Flowable container smoke/drill and `CP-T-050` React/TypeScript canvas, task inbox and trust-card UI (OIDC PKCE, WCAG 2.2 AA, typed client).
3. Start Stage 4 (`CP-T-040`): deterministic planner, durable deployment jobs, database adapter (Unity Catalog / Iceberg REST) and rollback with product service-principal execution.
4. Coordinate platform repository updates (Dex groups/product principals, OTLP dashboards, UC adapter/trust observations) and refresh D4 docs/evidence in both repos.

### Evidence Added

- `pytest -q`: 72 passed (baseline, PostgreSQL integration, Flowable stub, Git sync, trust/contracts and API security/concurrency suites).
- D4 compile/determinism/tickets/policy/contracts/agents/runtime/EWP/evidence/execution/assure/conformance/linter checks executed with results recorded in the evidence bundle and final summary.

## 2026-12-19 — Control-plane Stage 1 baseline build

**Status after session:** on-track

### Completed

- [x] `CP-T-002` — Python package, config, requirements and pytest setup under `src/control_plane/`.
- [x] `CP-T-010` — OIDC JWT/JWKS verification, issuer/audience/expiry/algorithm checks and security-group claim extraction; user vs product service-principal detection (`src/control_plane/identity.py`).
- [x] `CP-T-011` — Versioned project profiles in `config/project_profiles.yaml` and server-side security-group → profile authorization (`src/control_plane/profiles.py`, `src/control_plane/rbac.py`).
- [x] `CP-T-012` — Immutable audit recorder with initiator/executed-as attribution, project-profile versions, secret redaction, memory and append-only JSONL stores (`src/control_plane/audit.py`).
- [x] `CP-T-013` — Dependency-free OTLP/HTTP emitter (logs/metrics/traces/audit, async bounded queue, fail-open) and FastAPI request middleware (`src/control_plane/telemetry.py`).
- [x] `CP-T-014` — FastAPI baseline: `/health`, `/api/v1/me/permissions`, `/api/v1/access/check`, `/api/v1/audit/events`; 401/403 handlers, denied-access audit, no raw token exposure (`src/control_plane/app.py`).
- [x] `CP-T-015` — 21 tests passing (identity, RBAC, audit, telemetry, API); CI workflow runs pytest.
- [x] D4 sidecar activation for `CNT-API`, `CMP-RBAC`, `CMP-AUDIT`, `REL-API-IDP-01`, `REL-API-API-04`, `REL-API-DATAPLATFORM-01` with annotations, code_refs, test references and plan_refs; diagrams/tickets regenerated.
- [x] `CP-T-016` — Cross-project data-platform D4/docs integration complete: `EXT-CONTROL-PLANE` and planned OIDC/OTLP/UC flows in `data-platform/system.arch.yaml`; `docs/evidence/control-plane-integration.md`, `DEC-DP-029`, status/operations docs and regenerated views/checks in `data-platform`.
- [x] `CP-T-041` — Evaluated workflow engines and selected Flowable Open Source 8.0.0 (Apache-2.0 BPMN/DMN on PostgreSQL); modelled `CNT-WORKFLOW` and relationships `REL-API-WORKFLOW-01` / `REL-WORKFLOW-DB-01`; integration is `CP-T-042` in Stage 2/4.

### In Progress

- None.

### Blocked / Decisions Needed

- None.

### Next Session

1. Complete Stage 0 governance baseline (`CP-T-001` threat model/observability contract; `CP-T-003` EWP/evidence/execution/conformance gate).
2. Start Stage 2 (`CP-T-020` PostgreSQL schema/migrations, `CP-T-021` catalog/trust-card API, `CP-T-042` Flowable workflow integration).

### Evidence Added

- `pytest -q`: 21 passed (Stage 1 baseline).
- D4 doctor/compile/determinism/policy/contracts/agents/runtime/linter checks (see verification run).
