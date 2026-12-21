# Tasks: PLAN-CONTROL-PLANE-01

**Related:** [Plan](control-plane-plan.md) · [Progress log](progress-control-plane.md) · [D4 tickets](tickets.md) · [Architecture](../domains/delivery/control-plane/architecture/overview.md) · [Decisions](../decisions.md)

**Status:** in-progress
**Last updated:** 2026-12-20

> Tasks are ordered bottom-up by stage. Each task maps to D4 sidecar IDs and/or
> generated ticket IDs; implementation code lives under `src/`.

## Stage 1 baseline (implementation complete)

### [CP-T-002] Python package, configuration and test tooling

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API` / `D4-T-EF91AD9A`
- **Depends on:** none
- **Acceptance:**
  - [x] `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`
  - [x] `src/control_plane/` package and environment settings
  - [x] pytest configured with `src` root

### [CP-T-010] OIDC bearer-token verification

- **Status:** done
- **Traceability:** `REL-API-IDP-01` / `D4-T-63AF481A`
- **Depends on:** CP-T-002
- **Acceptance:**
  - [x] Verify JWT signature via JWKS, issuer, audience, expiry and allowed algorithms
  - [x] Extract security-group claims and distinguish user vs product service-principal identity
  - [x] Fail closed with 401/503; never retain raw tokens on the principal
  - [x] Tests: `tests/test_identity.py` (`Test_REL_API_IDP_01_*`)

### [CP-T-011] Versioned project profiles and server-side authorization

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-RBAC`, `REL-API-API-04` / `D4-T-434A5776`, `D4-T-FC249147`
- **Depends on:** CP-T-010
- **Acceptance:**
  - [x] Versioned profile catalog in `config/project_profiles.yaml`
  - [x] OIDC security-group → project-profile bindings; user and service principals use the same path
  - [x] Server-side `require()` decisions with denied decision metadata
  - [x] Tests: `tests/test_rbac.py` (`Test_REL_API_API_04_*`)

### [CP-T-012] Immutable audit records and redaction

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-AUDIT` / `D4-T-93F24FF2`
- **Depends on:** CP-T-011
- **Acceptance:**
  - [x] Audit records include initiator, executed_as, project profiles, outcome, rationale, correlation ID
  - [x] Memory and append-only JSONL stores
  - [x] Secret/token redaction; no raw token persisted
  - [x] Tests: `tests/test_audit.py`

### [CP-T-013] OTLP logs, metrics, traces and audit emission

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-AUDIT`, `REL-API-DATAPLATFORM-01` / `D4-T-30383729`
- **Depends on:** CP-T-012
- **Acceptance:**
  - [x] Dependency-free OTLP/HTTP exporter for logs, metrics, traces and audit
  - [x] Async bounded queue; fail-open when collector unavailable
  - [x] FastAPI request middleware records HTTP telemetry
  - [x] Tests: `tests/test_telemetry.py` (`Test_REL_API_DATAPLATFORM_01_*`)

### [CP-T-014] FastAPI API baseline

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API` / `D4-T-EF91AD9A`
- **Depends on:** CP-T-010, CP-T-011, CP-T-012, CP-T-013
- **Acceptance:**
  - [x] `/health` (public), `/api/v1/me/permissions`, `/api/v1/access/check`, `/api/v1/audit/events`
  - [x] Auth failures 401 with `WWW-Authenticate`; permission denials 403 audited
  - [x] RBAC-aware responses; no secrets or raw tokens returned
  - [x] Tests: `tests/test_app.py`

### [CP-T-015] Stage 1 test suite and CI wire-up

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API` / `D4-T-EF91AD9A`
- **Depends on:** CP-T-014
- **Acceptance:**
  - [x] `pytest -q` green (21 tests)
  - [x] CI installs `requirements-dev.txt` and runs tests
  - [x] D4 annotations and tests active for implemented nodes/relationships

### [CP-T-016] Cross-project data-platform D4 and integration requirements

- **Status:** done
- **Traceability:** `REL-API-IDP-01`, `REL-API-DATAPLATFORM-01`; data-platform `EXT-CONTROL-PLANE`
- **Depends on:** CP-T-010, CP-T-013
- **Acceptance:**
  - [x] Data-platform sidecar models `EXT-CONTROL-PLANE` and planned OIDC/OTLP/UC flows
  - [x] Data-platform docs record Dex security-group claims, product service-principal support, OTLP and UC adapter requirements (`docs/evidence/control-plane-integration.md`, `DEC-DP-029`)
  - [x] Both repositories' D4 artifacts/docs refreshed and checks green

## Stage 0 remaining (governance baseline)

### [CP-T-001] Threat model and observability/audit contract

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE` / plan Stage 0
- **Depends on:** CP-T-014
- **Acceptance:**
  - [x] Threat model covering token theft/replay, spoofed Git webhooks, confused deputy, trust-card staleness, deployment partial apply (`docs/domains/delivery/control-plane/security/threat-model.md`)
  - [x] Observability/audit contract: event fields, metric names, SLOs, retention, redaction, fail-open/closed rules (`docs/domains/delivery/control-plane/operations/observability-audit-contract.md`)
  - [x] Linked from architecture overview, plan and docs index

### [CP-T-003] EWP/evidence/execution baseline and conformance gate

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE` / plan Stage 0
- **Depends on:** CP-T-001
- **Acceptance:**
  - [x] Baseline EWP, evidence and execution artifacts validate (`docs/planning/control-plane.ewp.yaml`, `.evidence.yaml`, `.execution.yaml`)
  - [x] `d4 assure` + `d4 conformance` run in CI with policy gate and compose-derived runtime snapshot
  - [x] Stage 0 review recorded in progress log and architecture overview

## Stage 2 substrate (current implementation)

### [CP-T-020] PostgreSQL control-plane schema and migrations

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA`, `REL-API-DB-01`, `REL-API-DB-02`, `REL-API-DB-03`, `REL-API-DB-04`, `REL-API-DB-05` / `D4-T-C64CB140`, `D4-T-5AFC7E59`
- **Depends on:** CP-T-003
- **Acceptance:**
  - [x] Versioned schema for projects/workspaces/assets/links/profiles/principals/deployments/audit/trust snapshots/git syncs/workflow state (`src/control_plane/persistence/sql/0001_initial.up.sql`)
  - [x] Forward/rollback migration runner with checksum guard and CLI (`src/control_plane/persistence/migrations.py`, `migrate.py`)
  - [x] Optimistic versioning for assets and immutable append-only audit trigger
  - [x] Tests: `tests/test_migrations_postgres.py`, `tests/test_repository_postgres.py`

### [CP-T-021] Product catalog / trust-card API and persistence

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`, `CMP-TRUST`, `CMP-CONTRACTS`, `CNT-DB` / `D4-T-E701C7C7`, `D4-T-405873A8`, `D4-T-6FE79C2A`
- **Depends on:** CP-T-020
- **Acceptance:**
  - [x] Project/workspace/asset graph API with optimistic concurrency and server-side RBAC (`src/control_plane/interfaces/api/app.py`)
  - [x] Profile-scoped catalog search and product trust card with explicit fresh/stale/unknown and healthy/degraded/unhealthy/unknown statuses
  - [x] Trust snapshot ingestion with source timestamps and redaction; latest snapshot drives trust card and fail-closed publish/deploy gates
  - [x] Contract validation against asset/trust/manifest schemas with field-path errors and secret rejection
  - [x] Tests: `tests/test_contracts.py`, `tests/test_trust.py`, `tests/test_api_stage2.py`

### [CP-T-022] Git project manifest sync and webhooks

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC`, `REL-GIT-API-01`, `REL-API-GIT-01`, `REL-API-API-05` / `D4-T-C4D807AE`, `D4-T-6978A1EE`, `D4-T-0A745E2F`
- **Depends on:** CP-T-020
- **Acceptance:**
  - [x] Signed HMAC-SHA256 webhooks with delivery replay rejection and registered repository connections; webhook only enqueues pinned sync
  - [x] Branch/tag ref resolution pinned to 40-char commit SHA, manifest validation and transactional import with commit provenance
  - [x] Canvas manifest export validated and opened as reviewable pull request; provider credentials resolved from environment only
  - [x] Tests: `tests/test_git_sync.py`, `tests/test_api_stage2.py`

### [CP-T-042] Flowable workflow engine integration

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-WORKFLOW.CMP-ENGINE`, `REL-API-WORKFLOW-01`, `REL-WORKFLOW-DB-01`
- **Depends on:** CP-T-020, CP-T-041
- **Acceptance:**
  - [x] Pinned Flowable OSS 8.0.0 container config (`iac/compose.yaml`) and PostgreSQL schema/migrations (`src/control_plane/persistence/sql/`)
  - [x] Versioned BPMN definitions in Git for approval/lifecycle workflows (`src/control_plane/governance/workflow/definitions/deployment_approval.bpmn20.xml`, `asset_lifecycle.bpmn20.xml`) with approved-subset validation and process-definition versioning
  - [x] Control-plane REST adapter: deploy definition, start process, query/complete human tasks, external worker fetch/lock/complete and fail (`src/control_plane/governance/workflow/flowable.py`, `service.py`)
  - [x] Workflow-deployment-audit correlation, initiator/executed_as attribution, rationale enforcement and fail-closed engine outage with no auto-approval
  - [x] API endpoints for definition deployment, task inbox and task completion (`/api/v1/workflows/*`); no direct Flowable UI/IDM exposure
  - [x] Integration tests for start -> human task -> external task apply/reject flow using a stateful Flowable REST stub (`tests/test_flowable.py`, `tests/test_workflows.py`, `tests/test_api_stage2.py`); live Flowable OSS 8.0.0 compose smoke (definitions deployed via bootstrap, task approval, external-task apply/rollback) and React task inbox/timeline UI delivered under CP-T-050/CP-T-090

### [CP-T-090] Base working control plane end-to-end lifecycle

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS`, `CNT-API`, `CNT-DEPLOYER`, `CNT-WORKFLOW` / base local reference
- **Depends on:** CP-T-040, CP-T-042, CP-T-050
- **Acceptance:**
  - [x] Service-principal registration/list, workspace deployment history, project teardown and durable bootstrap (migration + bundled BPMN definitions) API/CLI with RBAC, audit, OpenAPI 0.4.0 contract and tests
  - [x] Compose reference stack starts UI, API, deployer, PostgreSQL 16.9, Flowable 8.0.0 and bootstrap on the shared data-platform network with migration/workflow bootstrap and OIDC/UC/keyvault wiring
  - [x] Unity Catalog adapter exchanges product tokens, creates Iceberg namespaces/tables through Iceberg REST, normalizes observed owner/properties/grants for idempotent apply/update, and drops tables on rollback; engine handles approved external-task idempotency and rollback status preservation
  - [x] React/TypeScript UI production build supports OIDC PKCE/password-reference login, creating a project/workspaces/service principals/assets, plan/apply/rollback, task inbox, trust cards and trust observations
  - [x] Live end-to-end drill against data-platform Dex + Flowable + Unity Catalog: create project/workspace/service principals/assets, record trust observation, plan, request apply, approve via Flowable task, verify UC tables/grants, rollback and verify table/namespace removal; project metadata deleted; evidence recorded
- **Notes:** Local reference uses Dex static users/product-principal clients with placeholder dev credentials and loops back over the `data-platform_default` network; production Dex federation/OpenBao hardening and platform OTLP trust feeds remain follow-ups.

### [CP-T-091] Browser login CORS and OIDC public-client token backchannel

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT`, `CNT-API`, `REL-CANVAS-IDP-01`, `REL-CANVAS-API-04` / DEC-CP-014
- **Depends on:** CP-T-050, CP-T-090
- **Acceptance:**
  - [x] Configured UI origins are allowlisted via FastAPI CORS middleware for preflight and responses (Authorization, Content-Type, If-Match, correlation headers; ETag exposed); disallowed origins receive no CORS allow header; no wildcard credentials
  - [x] Public `POST /api/v1/auth/oidc/token` backchannel exchanges authorization code + PKCE verifier server-side at the configured Dex token endpoint, validates request fields/redirect URI, returns only minimal token fields, fails closed on IdP errors and never logs/exposes verifier/token/secrets
  - [x] UI OIDC client uses the configured tokenEndpoint (default API backchannel) with JSON request while preserving the direct-token-endpoint test seam; live browser-style PKCE login and authenticated API call work with CORS headers
  - [x] OpenAPI 0.4.1/contract/tests/docs/evidence updated; D4 gates green

## Stage 2+ (later increments)

### [CP-T-041] Evaluate workflow engines and select Flowable

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-WORKFLOW`, `CNT-WORKFLOW.CMP-ENGINE` / plan §2.2, DEC-CP-010
- **Depends on:** CP-T-011, CP-T-040 (planning)
- **Acceptance:**
  - [x] Compared Flowable Open Source, Temporal, Camunda 8, Dagster/Airflow, Bonita/jBPM/Activiti
  - [x] Selected Flowable Open Source 8.0.0 (Apache-2.0 BPMN/DMN, PostgreSQL, REST/external tasks)
  - [x] Modelled `CNT-WORKFLOW` in the sidecar with API and PostgreSQL relationships
  - [x] Documented decision and architecture overview

### [CP-T-030] Kind-specific asset contracts and trust validation

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CONTRACTS`, `CNT-API.CMP-TRUST` / `D4-T-6FE79C2A`
- **Depends on:** CP-T-021
- **Acceptance:**
  - [x] Kind-specific JSON Schema extensions for database, stream, logging, report, web_interface, pipeline, component and read-only agent_tool configs (`contracts/kinds/*.schema.json`), strict unknown-field rejection and secret-reference allowance
  - [x] Valid/invalid fixtures per kind (`tests/fixtures/kinds/*.json`) plus base schema semantic checks for ownership/contract/profile/principal/freshness SLA patterns
  - [x] Manifest/API profile existence validation and field-path rejection audits
  - [x] Quality/SLA/compatibility/deprecation gates block publish/deploy appropriately (stale/unknown/failing, compatibility none, retired/deprecated deploy, warn-only quality handling)
  - [x] Tests: `tests/test_asset_kinds.py`, `tests/test_trust.py`, `tests/test_contracts.py`, `tests/test_api_stage2.py`; contracts index updated with 8 kind contracts and asset schema v0.2.0

### [CP-T-040] Deployment engine, database adapter and rollback

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.*`, `CNT-API.CMP-POLICY`, `REL-DEPLOYER-*`, `REL-API-API-02`, `REL-API-API-03` / `D4-T-11CE8CA9`, `D4-T-8E26DDE8`, `D4-T-09796DAC`, `D4-T-8FA86472`, `D4-T-E93B29D5`, `D4-T-A9FCA265`
- **Depends on:** CP-T-020, CP-T-030
- **Acceptance:**
  - [x] Durable PostgreSQL deployment jobs with leases, expiry reclaim, attempts/max_attempts, retry/failure recording, awaiting-approval release and cancellation (`0002_deployment_engine.up.sql`, repository) — `tests/test_deployment_repository_postgres.py`
  - [x] Deterministic dependency-ordered planner with create/update/noop steps, plan hash, summary and rollback steps (`src/control_plane/delivery/deployer/planner.py`) — `tests/test_planner_policy.py`
  - [x] Trust/policy gates (freshness/SLA/quality/compatibility/lifecycle and separation-of-duties approvals) fail closed without adapter writes (`deployer/policy.py`, `engine.py`) — `tests/test_planner_policy.py`, `tests/test_deployment_engine.py`
  - [x] Apply/rollback executor runs under product service-principal tokens from `CMP-SPBROKER` (`HttpServicePrincipalBroker` with provider-neutral keyvault broker client/OpenBao boundary), recording per-step actions, audit and OTLP metrics/traces — `tests/test_spbroker.py`, `tests/test_deployment_engine.py`
  - [x] Unity Catalog/Iceberg REST database adapter observes/converges schema/table metadata, classification/contract properties and grants, idempotent updates/deletes with fail-closed errors (`deployer/adapters/database.py`) — `tests/test_database_adapter.py`
  - [x] Deployment request now creates durable jobs (plan queued, apply/rollback awaiting approval), workflow task completion records approvals/releases or fails jobs, stored plan endpoint `/api/v1/deployments/{deploymentId}/plan`, OpenAPI 0.3.0 — `tests/test_workflows.py`, `tests/test_api_stage2.py`, `tests/test_openapi_contract.py`
  - [x] Deployer worker CLI drains jobs/external tasks (`deployer/worker.py`) and reference compose stack includes deployer service — `tests/test_worker.py`

### [CP-T-050] React/TypeScript canvas and trust-card UI

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.*`, `REL-CANVAS-*` / `D4-T-EBE056C0`
- **Depends on:** CP-T-021, CP-T-040
- **Acceptance:**
  - [x] React/TypeScript/Vite SPA under `src/ui/` with typed API client and OIDC Authorization Code + PKCE session
  - [x] Drag/drop workspace canvas (assets by kind, source/destination links) with graph model validation
  - [x] Catalog and product trust-card view with explicit freshness/quality/health/trust statuses and lineage/provenance
  - [x] Deployment preview/plan/gate/status view and approval/task inbox with rationale enforcement and workflow timeline
  - [x] Read-only access/profile/service-principal view; RBAC-aware UX projection and accessible/loading/error states
  - [x] Vitest/Testing Library tests (20 passed) + TypeScript/Vite production build; D4 active annotations/evidence and docs updated before build

### [CP-T-120] Plan-bound approvals, task authorization and workflow history

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`, `CNT-WORKFLOW.CMP-ENGINE`, `CNT-DEPLOYER.CMP-APPLY`, `CNT-CANVAS.CMP-DEPLOYVIEW` / `EWP-CONTROL-PLANE-15` / `DEC-CP-019`
- **Depends on:** CP-T-040, CP-T-042, CP-T-109, CP-T-110
- **Acceptance:**
  - [x] Apply/rollback requests generate and persist the deterministic plan + gate before starting the Flowable approval task; task/instance metadata and API expose `planHash`, summary and gate result
  - [x] Approval completion records `planHash`; apply executes only when the approved `planHash` matches a freshly re-planned unchanged state; changed desired/observed state or mismatched approval fails closed without adapter writes
  - [x] Task completion enforces separation of duties (approver != deployment initiator) and project/workspace + candidate-profile visibility; rationale required for approve/reject; claim/unclaim endpoints with audit; workflow instance status updated on decisions/external tasks
  - [x] Workflow history/approvals APIs (`GET /api/v1/deployments/{id}/approvals`, `GET /api/v1/workflows/instances`, `GET /api/v1/workflows/instances/{id}`) with deployment RBAC; UI task detail shows plan-binding facts and deployment approvals use the API
  - [x] Migration 0003 adds deployment initiator/executed-as kinds and approval plan hash; OpenAPI 0.5.0 / d4.contracts updated
  - [x] Remove inherited API healthcheck from the shared image so the deployer worker is not unhealthy; CI runs UI tests/build and compose config validation alongside backend/D4 gates
  - [x] Tests red→green (backend plan binding, SoD, visibility, claim, history/RBAC, migration; UI task plan facts/approvals) and live Flowable/UI smoke evidence captured

### [CP-T-124] Web interface adapter (Supabase Storage)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-WEBADAPTER`, `REL-DEPLOYER-DATAPLATFORM-06`, `REL-DEPLOYER-DEPLOYER-07` / `EWP-CONTROL-PLANE-19` / `DEC-CP-023`
- **Depends on:** CP-T-040
- **Acceptance:**
  - [x] Planner produces deterministic web interface desired state (private/public Supabase bucket + governance manifest with route/authProfile/framework/sourcePath, validating config)
  - [x] Adapter converges bucket public flag/object content idempotently, restores prior state or deletes created bucket on rollback, and fails closed with redacted storage errors
  - [x] Engine/worker dispatch and `supabase_web` adapter telemetry/audit; live Supabase bucket/object drill verified and rolled back

### [CP-T-125] Pipeline adapter (Supabase Storage + Dagster validation)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PIPELINEADAPTER`, `REL-DEPLOYER-DATAPLATFORM-07`, `REL-DEPLOYER-DEPLOYER-08` / `EWP-CONTROL-PLANE-19` / `DEC-CP-023`
- **Depends on:** CP-T-040
- **Acceptance:**
  - [x] Planner produces deterministic pipeline manifest (orchestrator/job/schedule/engine/inputs/outputs/governance) with validation
  - [x] Adapter validates target Dagster job through GraphQL, converges manifest in platform storage, restores/deletes on rollback and fails closed on storage/Dagster errors
  - [x] Engine/worker dispatch, `supabase_dagster_pipeline` telemetry/audit, live Dagster/storage drill verified and rolled back

### [CP-T-126] Component adapter (Portainer / Docker containers)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-COMPONENTADAPTER`, `REL-DEPLOYER-DATAPLATFORM-08`, `REL-DEPLOYER-DEPLOYER-09` / `EWP-CONTROL-PLANE-19` / `DEC-CP-023`
- **Depends on:** CP-T-040
- **Acceptance:**
  - [x] Planner produces deterministic component desired state (runtime/image/command/replicas/labels) with validation
  - [x] Adapter creates/starts/replaces/restarts/deletes containers through Portainer API with governance labels, idempotent observation and fail-closed redacted errors
  - [x] Engine/worker dispatch, `portainer_component` telemetry/audit, live container create/verify/rollback drill

### [CP-T-127] Agent tool adapter (read-only allow-listed contract in platform storage)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-AGENTTOOLADAPTER`, `REL-DEPLOYER-DATAPLATFORM-09`, `REL-DEPLOYER-DEPLOYER-10` / `EWP-CONTROL-PLANE-19` / `DEC-CP-023`
- **Depends on:** CP-T-040
- **Acceptance:**
  - [x] Planner produces deterministic read-only agent tool contract (toolName/readOnly/maxRows/timeoutSeconds/allowedTables/governance) with validation
  - [x] Adapter converges private bucket/contract object idempotently, restores/deletes on rollback and fails closed with redacted storage errors
  - [x] Engine/worker dispatch, `supabase_agent_tool` telemetry/audit, live storage contract drill verified and rolled back

### [CP-T-123] Report adapter (Grafana dashboards + Metabase questions)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-REPORTADAPTER`, `REL-DEPLOYER-DATAPLATFORM-05`, `REL-DEPLOYER-DEPLOYER-06` / `EWP-CONTROL-PLANE-18` / `DEC-CP-022`
- **Depends on:** CP-T-040, CP-T-121, CP-T-122
- **Acceptance:**
  - [x] Planner produces deterministic report desired state for `format=dashboard|export` (Grafana dashboard in Platform folder with governance tags/description/text panel) and `format=question` (Metabase card in Cube semantic layer requiring bounded `configuration.query`), validating semantic model, refresh schedule, audience and query
  - [x] Report adapter observes and idempotently converges Grafana dashboards and Metabase cards (create/update/delete/restore, format switch cleanup) with Grafana Basic/Bearer auth and Metabase session auth, fail-closed redacted errors and no credential/query leakage
  - [x] Engine dispatches report assets per kind with `grafana_metabase` adapter metric/audit; worker wires report adapter from Grafana and `METABASE_URL`/credential env settings
  - [x] Report contract optional `query` field, OpenAPI 0.8.0/d4.contracts, compose/env example and docs updated
  - [x] Tests red→green (planner report states/validation, adapter dashboard/question create/update/delete/outage, engine mixed report apply/noop/rollback, worker/compose) and live Grafana/Metabase report drill evidence captured

### [CP-T-122] Logging sink adapter (OTel telemetry topic + Grafana dashboard)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-LOGGINGADAPTER`, `REL-DEPLOYER-DATAPLATFORM-04`, `REL-DEPLOYER-DEPLOYER-05` / `EWP-CONTROL-PLANE-17` / `DEC-CP-021`
- **Depends on:** CP-T-040, CP-T-121
- **Acceptance:**
  - [x] Planner produces deterministic logging desired state mapping `platform.<signal>` datasets to telemetry Kafka topics and `obs.<signal>` tables, parsing retention, validating classification filters (defaulting to asset classification), redaction policy/alert route and governed Grafana dashboard metadata/panels
  - [x] Kafka/Grafana logging adapter observes and idempotently converges telemetry topic retention/cleanup and Grafana dashboard (folder lookup, tags, description, text panel, update/delete/restore) as the product service principal with fail-closed redacted errors and credential-free audit/logs
  - [x] Engine dispatches logging assets per kind with `grafana_logging` adapter metric/audit; worker wires logging adapter from `KAFKA_BOOTSTRAP_SERVERS`/`GRAFANA_URL`/credential env settings
  - [x] OpenAPI 0.7.0/d4.contracts updated; compose/env example pass Grafana and Kafka endpoints; contract/docs updated
  - [x] Tests red→green (planner logging state/filter/defaults, adapter create/update/delete/outage, mixed engine apply/rollback, worker/compose) and live Kafka/Grafana logging drill evidence captured

### [CP-T-121] Stream asset adapter (Kafka + Apicurio Registry)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-STREAMADAPTER`, `REL-DEPLOYER-DATAPLATFORM-03`, `REL-DEPLOYER-DEPLOYER-04` / `EWP-CONTROL-PLANE-16` / `DEC-CP-020`
- **Depends on:** CP-T-040, CP-T-120
- **Acceptance:**
  - [x] Planner produces deterministic stream desired state (topic, partitions, retention, cleanup policy, schema subject/compatibility/payload, governance metadata) and mixed database+stream dependency-ordered plans while unsupported kinds still fail closed
  - [x] Kafka/Apicurio adapter observes and idempotently converges topics (create/update partitions and configs, delete; reject partition shrink) and JSON schemas (create/update content, compatibility rule, metadata labels, delete on rollback) as the product service principal with fail-closed redacted errors
  - [x] Engine dispatches observation and convergence per asset kind, records adapter-specific metrics (`kafka_apicurio`) and audit metadata; worker wires stream adapter from `KAFKA_BOOTSTRAP_SERVERS`/`APICURIO_REGISTRY_URL`
  - [x] Stream contract document-registered schema optional field and OpenAPI 0.6.0/d4.contracts updated; compose passes Kafka/Apicurio endpoints to the deployer
  - [x] Tests red→green (planner stream state/retention parsing, adapter multi-adapter engine apply/rollback/failure, contract validation) and live Kafka/Apicurio drill evidence captured

### [CP-T-060] Remaining asset adapters

- **Status:** todo
- **Traceability:** Stage 6 assets (stream/logging/report/web/pipeline/component/agent tool)
- **Acceptance:** each adapter follows plan/apply/rollback + service-principal + audit/telemetry + trust gate.

### [CP-T-070] Deployment targets, physical isolation and multi-runtime

- **Status:** done
- **Traceability:** Stage 7 deployment-target model
- **Acceptance:**
  - [x] Migration 0004 / repository / API register logical and physical targets (kind, region, capabilities, secret-ref credentials, health, quotas, network policy), run target smoke validation and pin/move workspaces
  - [x] Deployment engine enforces target health, capabilities and maxAssets quotas, includes target identity in plan hash and audit metadata
  - [x] Cross-workspace links require explicit separation-of-duties approval with classification checks; unapproved/insufficient links rejected
  - [x] OpenAPI 0.10.0, docs, evidence and live Stage 7 target/cross-workspace drill
  - [x] Stage 8 follows for backup/restore, chaos drills, SLO/runbooks and release bundle

### [CP-T-080] Operational hardening and release readiness

- **Status:** done
- **Traceability:** Stage 8 / `SYS-CONTROL-PLANE.CNT-API.CMP-OPS` / `EWP-CONTROL-PLANE-21` / `DEC-CP-025`
- **Acceptance:**
  - [x] Readiness probe `/ready` checks PostgreSQL, Flowable and OIDC/JWKS and fails closed 503; worker heartbeats are persisted and surfaced as stale/healthy in operations status
  - [x] `config/operations/operations.yaml` validated against `CONTRACT-CONTROL-PLANE-OPERATIONS`; `/api/v1/operations/status` exposes owner/on-call, SLOs, alerts, readiness, worker heartbeats and recent actions with RBAC
  - [x] Audited operations APIs for break-glass activate/close, secret/key rotation records and backup/restore/chaos drill evidence reject inline secrets and enforce `operations.manage`/`operations.read`
  - [x] Dual-secret Git webhook rotation (`GIT_WEBHOOK_SECRET_PREVIOUS`) supports zero-downtime rotation with fail-closed signature checks
  - [x] PostgreSQL backup/restore tooling verifies digest, schema versions, metadata row counts and audit immutability; live drill restores into scratch DB and cleans up
  - [x] Live operations drill covers readiness, SLO/alert status, break-glass, rotation record, backup/restore, Flowable outage fail-closed/recovery and worker heartbeat
  - [x] Runbooks, on-call map, rotation/break-glass procedures and release checklist complete; final evidence bundle, D4 gates, release v1.0.0 tagged/pushed


### [CP-T-140] Git proposal client and UI-managed project promotion

- **Status:** done
- **Traceability:** `DP-T-013` / `DEC-CP-026` / `EWP-CONTROL-PLANE-22` / `SYS-CONTROL-PLANE.CNT-API.CMP-GITPROPOSALS` / `CMP-PROMOTION` / `CNT-CANVAS.CMP-PROMOTIONVIEW`
- **Depends on:** `CP-T-080`, platform `DP-T-012`
- **Acceptance:**
  - [x] Project repository binding and `git-managed`/`ui-managed` delivery modes; Forgejo/Gitea provider support; migration 0006 and repository/API validation
  - [x] Proposal API opens real branch/commit/PR with base-commit concurrency checks, stores proposal metadata, refreshes pipeline status and computes manifest drift; audited
  - [x] Immutable project versions and UI-managed promotion API with diff, separation-of-duties approval/rejection and rollback calling only the platform Deployment API as `svc-control-plane`; git-managed projects reject UI promotion
  - [x] UI Git view: Save and propose change, PR link/commit/pipeline status/drift; UI-managed version/promotion diff and approval/rollback display
  - [x] OpenAPI 1.1.0, tests, live dual-workflow drill evidence and docs/planning updates

## Platform alignment (2026-12-19)

### [CP-T-095] D4 v2.11.0 upgrade, Alembic display-name rename and anatomy theme

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE` / `EWP-CONTROL-PLANE-06`
- **Depends on:** CP-T-001, CP-T-003
- **Acceptance:**
  - [x] Vendored D4 compiler, linter and schema match upstream v2.11.0 (`tools/`, `d4_linter.py`, `schema/`)
  - [x] Display names renamed to Alembic in the sidecar, hand-written docs, OpenAPI title and UI; traceability IDs and infrastructure identifiers unchanged
  - [x] `themes/anatomy.yaml` (v2.11 anatomy candidate plus node width/height overrides) is the project theme in `d4.config.yaml`
  - [x] All 36 artifacts regenerated, deterministic and fresh; linter 0 errors; policy/contracts/agents/runtime/EWP/evidence/execution validate; pytest and UI tests green

## Design system (2026-12-19)

### [CP-T-100] Alembic design-system theme layer and UI restyle

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME`, `REL-CANVAS-THEME-01` / `EWP-CONTROL-PLANE-07` / `DEC-CP-015`
- **Depends on:** CP-T-050
- **Acceptance:**
  - [x] `themes.css` defines the three themes with the specification's tokens; `theme.ts` and `ThemeSwitcher` persist and switch `data-theme` (localStorage `alembic-theme`, `prefers-color-scheme` fallback)
  - [x] Existing views consume tokens only (no colour literals outside `themes.css`), DIKW accents applied, numeric elements use tabular-nums, fonts loaded per the specification
  - [x] Vitest tests cover the theme module, the switcher, the token-only rule and the asset node; pytest and UI suites stay green
  - [x] Visual check of every view in the three themes; planning, EWP, evidence and execution artifacts updated
- **Notes:** The canvas nodes rendered as empty boxes because the `asset` node type had no renderer; `AssetNode` fixes that (TDD). Layout hierarchy and DIKW signature components wait for the missing sections of the specification.

## UX redesign (2026-12-19)

### [CP-T-105] UX design for the revised design system

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS` / `EWP-CONTROL-PLANE-08`
- **Depends on:** CP-T-100
- **Acceptance:**
  - [x] Review of `docs/planning/alembic-design-system-specification.md` against the implemented theme layer: token deltas, new rules and conflicts recorded
  - [x] UX design document with information architecture, app shell, DIKW mapping, component specs, screen specs, keyboard/accessibility, responsive rules, migration and phased plan
  - [x] Static prototype with the five views, command palette and three themes, plus screenshots
- **Notes:** Open questions (dark first visit, superseded guide, prototype location, phase order) are listed in the design document.

### [CP-T-106] Token and theme-layer migration (P0)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-THEME` / `DEC-CP-015`
- **Depends on:** CP-T-105
- **Acceptance:**
  - [x] Tokens renamed to the revised specification; spacing, radius-pill, row-height and transition tokens added; status backgrounds derived with `color-mix`
  - [x] Zero-flash inline script in `index.html`; theme API is `ALEMBIC_THEMES` / `getTheme` / `setTheme` with no operating-system fallback
  - [x] Dot-grid canvas, tabular numerals per the specification, insight face reserved for insight text, Geist Sans bundled
  - [x] Tests updated (44 UI tests) and a three-theme visual check; canvas spacing fixed so edge labels fit

### [CP-T-107] App shell, DIKW rail and command palette (P1)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `CMP-THEME`
- **Depends on:** CP-T-106
- **Acceptance:**
  - [x] Top bar with breadcrumb switchers, palette trigger, environment, task bell and identity; left nav rail grouped Author / Operate with the theme menu
  - [x] Contextual action rail with the insight callout, one primary action and facts; context header with the 4-stage distillation rail
  - [x] `Cmd+K` palette (navigation, datasets, actions, themes) and `g` shortcuts; dialogs for project, workspace and asset creation
  - [x] Tests for the shell, rail, rail stages, palette, dialogs, stage mapping and insight text; App integration tests

### [CP-T-108] Workspace and Catalog views (P2)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `CMP-CATALOGVIEW`
- **Depends on:** CP-T-107
- **Acceptance:**
  - [x] Workspace view: the selected asset drives the context header, the 4-stage distillation rail, the status pill and the asset detail panel; declared links render in a compact table; canvas nodes report selection
  - [x] Catalog view: product list with selection and search, trust card with the four-cell status matrix and information tables for facts, lineage, provenance, access and support
  - [x] Rail insight and actions follow the selected asset or product, with one primary action per context
  - [x] Tests for both views, canvas selection and the insight model; build; three-theme visual check

### [CP-T-109] Deployments, Tasks and Access views (P3)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW`, `CMP-ACCESSVIEW`
- **Depends on:** CP-T-108
- **Acceptance:**
  - [x] Deployments view: lifecycle rail `PLANNED → GATED → APPROVED → APPLIED`, compact history with row selection, plan with steps and gate verdict, deployment facts, waiting and decided approvals
  - [x] Tasks view: inbox with selection, task detail with the API fields, approve/reject with the rationale rules, recent decisions from the audit trail
  - [x] Access view: principal card, profiles with permission chips, service-principal table, audit tail; registration and teardown are rail actions opening dialogs
  - [x] Rail actions for the operate sections with one primary per context, rationale dialog for requests, denied actions disabled with the reason; read-only states
  - [x] Tests for the three views, the insight model, the decision-trail stage rule and the App integration; build; three-theme visual check

### [CP-T-110] Responsive rules, keyboard shortcuts and state polish (P4)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS`
- **Depends on:** CP-T-109
- **Acceptance:**
  - [x] Breakpoints per the design: collapsed navigation at 1180 px, bottom sheet for the rail under 900 px with the primary action visible, sticky first column in tables, switchers stay reachable
  - [x] Keyboard: `Cmd/Ctrl+K`, `g` shortcuts, `/` focuses the table search, palette and dialogs trap Tab, dialogs return focus and keep it while the parent re-renders
  - [x] States: skeleton rows while loading, auto-dismissed success notice, inline errors with retry, read-only badges; reduced motion disables transitions and animations
  - [x] Accessibility: derived foregrounds reach 4.5:1 in all three themes (computed in a test), targets at least 32 px, navigation keeps accessible names when collapsed

### [CP-T-141] Domain-aligned control-plane package and documentation layout

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE` / `DEC-CP-027` / `EWP-CONTROL-PLANE-23`
- **Depends on:** CP-T-140
- **Acceptance:**
  - [x] D4-first decision/tasks/plan/EWP/execution updated and gates green before moves
  - [x] Packages moved into core/interfaces/identity/governance/delivery/persistence/observability/operations/secrets; imports, pyproject, Docker/Compose, scripts, tests and D4 annotations updated with clean cutover
  - [x] Hand-written docs moved under `docs/domains/delivery/control-plane/`; generated architecture outputs and references recompiled; selected docs snapshot publishable into data-platform site
  - [x] All backend/UI tests, build, compose config, D4 gates and evidence updated
- **Notes:** Central site snapshot is generated/checked by data-platform sync tooling; control plane remains the source of truth for its D4 sidecar.

### [CP-T-143] Adopt D4 v2.14.0 tooling and anatomy theme

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE` / `docs/planning/control-plane-plan.md`
- **Depends on:** CP-T-141
- **Acceptance:**
  - [x] Refresh vendored D4 tools/schema/skills/harness wrappers to v2.14.0
  - [x] Refresh `themes/anatomy.yaml` to the v2.14 anatomy candidate (tinted classes, `auto_node_height`, `display_width: 688`, `node_width: 340`) and regenerate all architecture artifacts/SVGs/tickets
  - [x] Update README/AGENTS/planning/evidence and verify compile/determinism/linter/contracts/EWP/evidence/execution/assurance/conformance plus pytest/UI/build/compose
- **Notes:** Latest upstream release is v2.14.0; sidecar schema remains 1.0.

### [CP-T-144] P0: OIDC callback login hook-order crash (React #310)

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL` / `DEC-CP-029`
- **Depends on:** CP-T-143
- **Acceptance:**
  - [x] Red-first UI regression test for OIDC callback login → authenticated shell transition
  - [x] Move all Git/promotion `useCallback` hooks above the authenticated/logged-out early return
  - [x] Rebuild/redeploy the control-plane stack (API/UI v1.2.3) and run Zava Playwright Test 01 against live UI
  - [x] Backend/UI tests, build, compose config, D4/assurance/conformance and evidence updated
- **Notes:** `React #310` occurred on the OIDC callback transition; running UI container was also stale (1.1.0 bundle). Recreated stack serves build 1.2.3.

### [CP-T-145] Zava feedback: project description and profile semantics/edit

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS` / `DEC-CP-030` / `EWP-CONTROL-PLANE-26`
- **Depends on:** CP-T-144
- **Acceptance:**
  - [x] New/Edit project dialog includes Project description and sends persisted description
  - [x] `PUT /api/v1/projects/{projectId}` updates description/profile with RBAC/visibility tests and audit `project.updated`
  - [x] Dialog explains profile access rule and warns for restrictive profiles; project description renders in the rail
- **Notes:** Backend test covers builder-only visibility and profile update restoring viewer/deployer visibility.

### [CP-T-146] Zava feedback: asset metadata, kind-specific config, edit path and link payload

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CONTRACTS`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW` / `DEC-CP-030` / `EWP-CONTROL-PLANE-26`
- **Depends on:** CP-T-144
- **Acceptance:**
  - [x] Asset contract optional `layer` + migration 0007 persistence; kind `*_ref` configuration values require `secret://`
  - [x] Shared asset create/edit form exposes Description, Classification, Layer, Source system, Lifecycle, Contract, Schema version, Freshness SLA, Trust quality declaration and all kind-specific configuration fields
  - [x] Edit asset rail action updates via clean schema-only payload; canvas link creation strips server fields (no HTTP 422)
  - [x] Trust cards/asset details show layer, source system, quality gate and source connection reference; tests red→green
- **Notes:** Product database namespace mapping remains one `catalog.schema.table` asset as documented.

### [CP-T-147] Zava feedback: governed source connections with secret references

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`, `SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA` / `DEC-CP-030` / `EWP-CONTROL-PLANE-26`
- **Depends on:** CP-T-144
- **Acceptance:**
  - [x] Source connection metadata API (`GET/POST /api/v1/workspaces/{id}/source-connections`) requires host/database/schema/username + `secret://` ref only
  - [x] Validate and discover endpoints resolve via KeyVault broker, persist validated/failed state and discovered tables, redact errors and audit outcomes
  - [x] UI Source connections dialog can register, validate and discover PostgreSQL tables; asset detail exposes source system/source connection
  - [x] RBAC, fail-closed redaction, migration/repository and API tests red→green
- **Notes:** Live validation depends on a seeded KeyVault broker secret reference; broker absence fails closed with 503.

### [CP-T-148] Zava feedback: governed pipeline ingestion run trigger and history

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS` / `DEC-CP-030` / `EWP-CONTROL-PLANE-26`
- **Depends on:** CP-T-146
- **Acceptance:**
  - [x] `POST/GET /api/v1/workspaces/{id}/assets/{assetId}/ingestion-runs` validates pipeline kind/job and triggers Dagster GraphQL `launchRun` with rationale/initiator and redacted failures
  - [x] Migration 0007 `ingestion_runs` retains triggered/failed history; RBAC and audit tested
  - [x] UI trigger dialog and ingestion run history on workspace pipeline asset; compose API wire receives Dagster GraphQL URL
  - [x] Pipeline dialog exposes orchestrator/job/schedule/engine/inputs/outputs
- **Notes:** Final Dagster run status polling/refresh is a follow-up; trigger records the launched Dagster run id.

### [CP-T-149] Zava feedback: task inbox auto-refresh and builder deployment fetch gating

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL` / `DEC-CP-030` / `EWP-CONTROL-PLANE-26`
- **Depends on:** CP-T-144
- **Acceptance:**
  - [x] Task inbox polls every 3s and refreshes on focus/visibility with visible refreshing state
  - [x] Deployment fetches are gated by `deployment.read`; builder sessions no longer request forbidden deployments
  - [x] UI tests cover focus-triggered inbox refresh and builder no-deployment-fetch behaviour
- **Notes:** Existing manual Refresh tasks remains available.

### [CP-T-150] Zava feedback 012: authenticated KeyVault broker calls for source validation

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG`, `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER` / `DEC-CP-031` / `EWP-CONTROL-PLANE-27`
- **Depends on:** CP-T-147
- **Acceptance:**
  - [x] OIDC client-credentials token source caches/attaches bearer token to `HttpSecretBrokerClient`; tokens/secrets excluded from errors/repr
  - [x] API and deployer broker clients wired with token source; deployer compose receives service-principal client credentials
  - [x] Source validation distinguishes broker-auth failure in redacted `lastError`/error code; unit tests assert Authorization header and fail-closed missing-secret path
  - [x] Live source connection `zava-postgres-source` validates and discovers `retail.*` tables against KeyVault broker
- **Notes:** Release v1.2.5; redeployed control-plane stack and verified Test 05 live.

### [CP-T-151] Zava feedback 015: Silver/Gold transformation trigger and UI

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS` / `DEC-CP-032` / `EWP-CONTROL-PLANE-28`
- **Depends on:** CP-T-150
- **Acceptance:**
  - [x] Migration 0008 `transformation_runs`; repository/API `GET/POST /api/v1/workspaces/{workspaceId}/transformations` with target mapping, RBAC, audit, redacted trigger failure
  - [x] UI Workspace **Transformations** dialog with Silver/Gold triggers, rationale and recent run history
  - [x] Backend/UI tests red-green; OpenAPI v1.2.6; live trigger of platform jobs and Zava Test 09 verification
- **Notes:** Platform-owned job code remains in data-platform (DP-T-019); control plane triggers registered jobs only.

### [CP-T-152] Zava feedback 017: report definitions, visuals/filters and query preview

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-CONTRACTS`, `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER`, `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-REPORTADAPTER`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS` / `DEC-CP-033` / `EWP-CONTROL-PLANE-29`
- **Depends on:** CP-T-151
- **Acceptance:**
  - [x] Report contract supports governed dataset, metrics, dimensions, filters and panels with Gold-only dataset validation and safe identifiers/filters
  - [x] Planner produces real Grafana data panels/Cube SQL targets + filter variables/refresh or Metabase questions with generated/validated queries; legacy metadata-only reports remain compatible
  - [x] API `POST /api/v1/workspaces/{workspaceId}/reports/validate` returns normalized definition and query preview with RBAC/audit
  - [x] Report asset dialog exposes dataset, dimensions, metrics/measures, panels/visuals, filters and query preview/validation controls
  - [x] Backend/UI tests red→green; OpenAPI v1.2.7; live report validation and Zava Test 12 verification
- **Notes:** Data-platform registers the Zava Gold Cube semantic model and Grafana Cube SQL datasource (`DP-T-020`).

### [CP-T-153] Zava feedback 018: reconcile ingestion/transformation run status with Dagster

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI`, `SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA` / `DEC-CP-034` / `EWP-CONTROL-PLANE-30`
- **Depends on:** CP-T-152
- **Acceptance:**
  - [x] Migration 0009 run status enum `triggered|running|success|failed`; OpenAPI v1.2.8/UI types updated
  - [x] Dagster `runOrError` status lookup and fail-open list reconciliation for ingestion/transformation runs with versioned updates/redacted errors
  - [x] Backend tests red→green; live v1.2.8 deploy and existing run history converged to success
- **Notes:** Resolves the minor observation in `from-zava/018`; trigger-time response still reports initial `triggered`.
### [CP-T-154] Zava feedback 021: Git provider credentialsRef UI/API and broker resolution

- **Status:** done
- **Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC`, `SYS-CONTROL-PLANE.CNT-API.CMP-GITPROPOSALS`, `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS` / `DEC-CP-035` / `EWP-CONTROL-PLANE-31`
- **Depends on:** CP-T-153
- **Acceptance:**
  - [x] Project source/binding returns `credentialsRef`; GitView exposes editable Credentials reference and sends it on bind
  - [x] `HttpGitProviderClient` resolves the configured reference through broker (default path when omitted), validates references and fails closed when unavailable
  - [x] Proposal/drift/canvas-PR/status operations pass project credentialsRef to provider; local `control-plane-up.sh` seeds Forgejo token into OpenBao
  - [x] Backend/UI tests red→green; live seeded-broker proposal flow verified
- **Notes:** Platform-side `git-provider-secret-init` seeds `control-plane/git/forgejo/token` from `GIT_FORGEJO_TOKEN`; no token values are logged or committed.

## Summary

| Metric | Count |
| :--- | :--- |
| Total tracked tasks | 53 |
| Done | 52 |
| In progress | 0 |
| Todo | 1 |
| Blocked | 0 |

## Done definition

- [x] Task acceptance criteria checked with code/tests/docs
- [x] D4 sidecar statuses, annotations, tests and `plan_refs` updated and compiled
- [x] `d4_linter.py`, policy/contracts/agents/runtime checks and pytest pass
- [x] Docs, diagrams and tickets regenerated and committed
