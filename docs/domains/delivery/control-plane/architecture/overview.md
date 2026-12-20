# Architecture Overview — Alembic Control Plane

The source of truth for this design is [`../../../../../system.arch.yaml`](../../../../../system.arch.yaml).
Compiled views live under `docs/domains/delivery/control-plane/architecture/`; start with the generated
[`index.md`](index.md) or read the rendered
[`L2.md`](L2.md) container view and the component views
[`L3-api.md`](L3-api.md), [`L3-canvas.md`](L3-canvas.md),
[`L3-deployer.md`](L3-deployer.md) and [`L3-db.md`](L3-db.md).

> Stage 0 governance, Stages 1–8 and Phase E Git proposal/promotion integration are delivered in v1.1.0, with all eight asset-kind
> adapters, logical/physical deployment targets and operational hardening active: identity/RBAC/audit/OTLP, PostgreSQL metadata/
> trust/Git/workflow substrate, kind-specific asset contracts, deterministic
> deployment engine (durable jobs, leases/retries, trust/separation-of-duty
> policy, Unity Catalog/Iceberg database adapter, Kafka/Apicurio stream adapter,
> OTel/Grafana logging sink adapter, Grafana/Metabase report adapter and
> rollback) and provider-neutral keyvault broker integration are `active` in
> the D4 sidecar. Remaining asset adapters
> and physical targets remain `planned` until their stages land. See
> [threat model](../security/threat-model.md) and
> [observability/audit contract](../operations/observability-audit-contract.md).

## System boundary

`SYS-CONTROL-PLANE` (Alembic Control Plane) is a separate system with
its own D4 sidecar and repository. It composes governed data-product assets
and deploys them onto the existing `EXT-DATA-PLATFORM` runtime:

| Container | Type | Responsibility |
| :--- | :--- | :--- |
| `CNT-CANVAS` | `ui` | React/TypeScript SPA: drag-and-drop workspace canvas, deployment preview/audit view, project-profile view, typed API client. |
| `CNT-API` | `service` | FastAPI service: project/workspace/asset catalog, security-group/project-profile RBAC, policy and approvals, contract validation, deployment API, audit/telemetry. |
| `CNT-DEPLOYER` | `service` | Durable job worker, deterministic plan engine, apply/rollback executor, product service-principal broker and all eight asset-kind adapters active. |
| `CNT-WORKFLOW` | `service` | Flowable Open Source 8.0.0 BPMN process engine for approvals, asset lifecycle and policy workflows; human tasks via API/React inbox, external tasks via deployer/REST. |
| `CNT-DB` | `database` | PostgreSQL metadata store: versioned schema for catalog, profiles, principal bindings, deployments, approvals, workflow state and audit index. |

External systems are the platform OIDC identity provider (`EXT-IDP`), the
existing Alembic (`EXT-DATA-PLATFORM`) and the
organization Git provider (`EXT-GIT`: GitHub or a similar service hosting
project manifests). Human actors are the Data Product Builder (`PER-BUILDER`)
and Platform Approver (`PER-APPROVER`).

`CNT-API.CMP-GITSYNC` connects the control plane to `EXT-GIT`: it verifies
signed webhooks or polls configured repositories, imports declarative project
manifests at a pinned commit SHA and can open reviewable pull requests for
canvas-authored changes.

`CNT-API.CMP-TRUST` builds the user-facing product trust cards and catalog
search, combining asset definitions, contracts, declared links, runtime
lineage/provenance, freshness/quality/health observations and project-profile
access scope. `CNT-CANVAS.CMP-CATALOGVIEW` renders that catalog and trust-card
view and exposes publish/deploy gate status.

## Multi-product model

The control plane manages many products in one service:

- **Project** — a product/initiative boundary with owner, project profile and
  security-group assignments.
- **Workspace** — an editable/deployable canvas inside a project, mapped to a
  logical environment; may reference a deployment target.
- **Asset** — a governed node on the workspace canvas. Supported kinds:
  `database`, `stream`, `logging`, `report`, `web_interface`, `pipeline`,
  `component`, `agent_tool`.
- **Link** — a directed source/destination relationship between assets, with
  protocol and data classification.
- **Asset contract** — every asset declares owner, classification, freshness
  SLA, schema version, contract ID, required project profile and a product
  service principal (`contracts/asset.schema.json`).

## Identity and access model

Two principal planes are deliberately separated:

1. **User identity** — humans authenticate through `EXT-IDP` using OIDC
   Authorization Code + PKCE. The API validates bearer tokens and resolves
   group/scope claims. User identity initiates and approves actions.
2. **Product service principals** — scheduled/system tasks execute as
   product-aligned service principals. A product may have several (for example
   deploy, runtime and serve). Client-credentials tokens are obtained and used
   only by the backend/deployer, never exposed in the browser. Audit records
   keep both `initiator` and `executed_as`.

Authorization is entirely server-side:

```text
OIDC security group / claim
        ↓ mapping
versioned project profile (collection of permissions)
        ↓
API/deployer permission check → allow or 403 + audit
```

## Product trust: solving "I don't trust this data"

The most common data-platform complaint is uncertainty: who owns an asset, is
it fresh, is it correct, what broke, where did it come from, who is allowed to
use it? Every asset therefore carries `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`
(`contracts/product-trust.schema.json`) and the API exposes a searchable product
catalog and trust card (`CNT-API.CMP-TRUST`, `CNT-CANVAS.CMP-CATALOGVIEW`) with:

- owner/team, contract ID + schema version, classification and lifecycle
  (`draft`/`published`/`deprecated`/`retired`);
- freshness SLA, last successful run, freshness status and health status;
- quality checks, quarantine target, quality status and deployment gate
  (`block-publish`/`block-deploy`/`warn-only`);
- declared and runtime lineage plus provenance fields;
- provider/repository/manifest path/commit SHA/deployment ID provenance;
- discoverability and required project profile;
- schema compatibility, deprecation policy and breaking-change approver;
- support contact/runbook and observability health checks, freshness metric and
  alert route.

Missing or failing required trust data is shown explicitly as unverified/
`untrusted`/`draft`, and publish/deploy gates fail closed rather than implying
false confidence.

## Deployment lifecycle

1. The builder assembles assets and links in a workspace (directly or via a
   Git manifest); the API validates contracts, product trust declarations,
   graph integrity and permissions before persisting.
2. A deployment request creates a durable job and starts a versioned Flowable
   BPMN workflow correlated to the deployment/audit IDs. The deployer plans a
   deterministic desired-vs-observed diff, policy checks it, evaluates
   trust/quality/SLA/compatibility gates and stores the plan hash.
3. Required human approvals are Flowable user tasks exposed only through the
   control-plane API/React task inbox, recorded with approver identity, task ID
   and process definition version; service/apply steps are Flowable external
   tasks completed by the deployer under the product service principal.
4. Approved plans are applied idempotently in dependency order under the
   product service principal, with rollback checkpoints.
5. Active adapters cover all eight asset kinds: databases (Unity Catalog /
   Iceberg REST), streams (Kafka topics and Apicurio Registry JSON schemas),
   logging sinks (OTel telemetry topics and Grafana dashboards), reports
   (Grafana dashboards and Metabase questions), web interfaces and agent tools
   (Supabase Storage manifests), pipelines (storage manifests with Dagster job
   validation) and components (Portainer-managed containers), all through the
   same plan/apply/rollback pattern.

## Source connections and ingestion runs

Governed PostgreSQL source connectivity is modeled as workspace-scoped
`source_connections` metadata (migration `0007_zava_feedback`): engine/host/
port/database/schema/username plus a `secret://` reference only. Validation and
table discovery resolve the reference through the KeyVault broker, persist
`validated`/`failed` status, validation timestamp and discovered tables, audit
every attempt and return redacted fail-closed errors. Asset configuration
`*_ref` fields likewise accept only `secret://` values, and assets can declare
an optional medallion/serving `layer`.

Pipeline assets carry their Dagster orchestrator/job/schedule/engine/inputs/
outputs. `POST /api/v1/workspaces/{workspaceId}/assets/{assetId}/ingestion-runs`
discovers the job in Dagster GraphQL, launches it with `launchRun`, and stores
a durable `ingestion_runs` record with rationale, initiator, Dagster run id and
redacted failure status; the UI exposes the trigger dialog and run history.

## Deployable from GitHub or similar Git providers

A project can be authored on the canvas or as a declarative manifest in Git
(`contracts/project-manifest.schema.json`). The Git path is designed for
GitOps-style review and reproducibility:

1. `EXT-GIT` delivers a signed push/pull-request webhook, or the control plane
   polls the configured repository when webhooks are unavailable.
2. `CNT-API.CMP-GITSYNC` verifies the signature/replay window, resolves a
   branch/tag to a **pinned commit SHA**, fetches the manifest path and records
   the delivery/sync provenance.
3. The manifest is validated against contracts and project profiles, imported
   into the catalog at that commit, and can request a plan or apply through the
   standard approval flow.
4. Deployments and audit records retain repository, commit SHA and manifest
   path. Provider credentials are referenced from a secret store and never
   stored in the manifest, sidecar or browser.
5. Canvas edits can generate a manifest and open a reviewable pull request via
   the Git provider connection; direct canvas API edits remain possible where
   policy allows and are still audited.

## Workflow orchestration (Flowable)

Approval and lifecycle workflows are executed by **Flowable Open Source
8.0.0** (`CNT-WORKFLOW`, Apache-2.0, BPMN 2.0, PostgreSQL persistence,
JDK 17+/Spring Boot 4). We chose Flowable over Camunda 8 (production
self-managed licensing), Temporal (no BPMN/human task inbox out of the box),
and Dagster/Airflow (data pipeline scheduling, not human approvals).

- BPMN process definitions are versioned in Git and deployed through the
  control-plane API; process definition version is recorded on approvals and
  deployments.
- The control-plane API/deployer interact with Flowable via REST; human tasks
  are rendered in the React/TS task inbox through the API and completed via
  the API; service steps use Flowable external tasks fetched/completed by the
  deployer. The Flowable UI/IDM is not exposed directly to browsers.
- User identity comes from OIDC through the API; service tasks execute under
  the product service principal; every workflow instance correlates to
  deployment and audit IDs; workflow state/tasks/history live in the
  control-plane PostgreSQL schema.
- Dagster remains the data-pipeline orchestrator; Flowable never schedules
  data jobs.

## Isolation and deployment targets

Logical security segregation per project/workspace is the starting point.
Workspaces reference a deployment-target abstraction from the start so that
multiple physical runtimes — for example multiple Kubernetes clusters or
similar environments — can be added later without changing the asset or
permission model. Physical isolation, quotas and cross-workspace approvals are
staged in the plan.

## Observability, audit and security baseline

- Threat model and observability/audit contract: [threat model](../security/threat-model.md)
  and [observability/audit contract](../operations/observability-audit-contract.md).
- Implemented package layout under `src/control_plane/`: `api/` (FastAPI),
  `core/` (settings/errors), `identity/` (OIDC/profiles/RBAC),
  `observability/` (audit/OTLP), `contracts/` (schema validator), `domain/`
  (trust cards/gates), `persistence/` (PostgreSQL repository/migrations),
  `workflow/` (BPMN/Flowable/service/definitions), `git/` (provider/manifest
  sync/webhooks/canvas PRs), `deployer/` (durable jobs/worker, planner, policy,
  Unity Catalog/Iceberg adapter, service-principal broker, apply/rollback
  engine) and `secret_broker/` (provider-neutral keyvault broker client using
  `secret://` references; platform OpenBao broker is swappable behind that
  contract).
- Every mutation and deployment step produces an immutable audit record with
  actor, principal, project profile, outcome and correlation ID; PostgreSQL
  audit rows are append-only.
- OTLP logs, metrics and traces are emitted to the platform observability
  pipeline; telemetry failures never block core mutations.
- Authorization and IdP failures fail closed; secrets/credentials stay outside
  the browser, sidecar and git.
- Cross-boundary flows are marked in D4 with `data_classification` and
  `resilience`, shown in red, and require security review.


## Base working local reference

The reference compose stack (`iac/compose.yaml`) runs PostgreSQL 16.9,
Flowable OSS 8.0.0, the API, the deployer worker, a one-shot `bootstrap`
container (migrations, profile sync and bundled BPMN definitions) and the built
React/TypeScript UI on the shared `data-platform_default` network. It uses the
platform Dex issuer/JWKS (`http://dex:5556`), Unity Catalog token exchange
(`http://unitycatalog:8080/api/1.0/unity-control/auth/tokens`) and Iceberg REST
(`http://unitycatalog:8080/api/2.1/unity-catalog/iceberg`). Local reference
users (`alice@data-platform.local` builder, `bob@data-platform.local` deployer,
`carol@data-platform.local` approver, `viewer@data-platform.local` viewer) are
static Dex placeholders documented for local use only; product service
principals (`product-orders-*`, `product-catalog-*`, `product-analytics-*`) use
Dex client-credentials groups and backend-only credentials.

A repeatable drill (`scripts/control-plane-e2e.py`) creates a new project,
workspace, service-principal bindings and two linked database assets; records
trust observations; requests a deterministic plan; requests apply and completes
the Flowable approval task; verifies the created Unity Catalog/Iceberg tables
and runtime SELECT grants; records a deployment trust observation; rolls back
and verifies table/namespace removal; and deletes the project metadata. See
README for commands.

## Staged roadmap

The detailed multi-stage plan is in
[`../../../../planning/control-plane-plan.md`](../../../../planning/control-plane-plan.md) and the
architectural choices are recorded in [`../../../../decisions.md`](../../../../decisions.md).
