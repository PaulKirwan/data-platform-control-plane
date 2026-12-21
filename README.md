# Alembic Control Plane

A multi-product control plane for defining, governing and deploying governed
data products and platform assets. Product teams compose assets on a
drag-and-drop workspace canvas — databases, streams, logging, reports, web
interfaces, pipelines, components and agent tools — while identity, policy,
contracts, audit and observability are enforced by the control plane from the
first API call.

> **Status:** v1.1.0 delivers Stages 0–8 plus Phase E Git proposal/promotion integration: OIDC/RBAC/audit/OTLP, PostgreSQL schema/migrations, governed asset
> graph, kind-specific contracts and catalog/trust cards, Git manifest sync
> with signed webhooks/canvas PR export, Flowable BPMN workflow adapter/task
> API, durable deployment jobs with deterministic plan-first approvals bound to
> the reviewed plan hash, task claim/separation-of-duties controls, workflow
> history APIs, apply/rollback,
> Unity Catalog/Iceberg REST adapter with UC token exchange and rollback,
> Kafka/Apicurio stream adapter (topic provisioning, JSON schema registration,
> compatibility rules and rollback), logging sink adapter (telemetry topic
> retention/cleanup and governed Grafana dashboards), report adapter (governed
> Grafana dashboards and Metabase saved questions), web interface, pipeline,
> component and agent-tool adapters (Supabase Storage manifests, Dagster job
> validation and Portainer containers),
> product service-principal registration/broker, provider-neutral keyvault
> broker client, a React/TypeScript UI (OIDC PKCE login, canvas, catalog/trust
> cards, deployment/approval preview and task inbox, access/audit view) and a
> repeatable create → plan → approve → apply → verify → rollback drill against
> the platform. Remaining asset adapters (report, web interface, pipeline,
> component, agent tool) and physical targets (Stage 7) remain `planned`. Projects remain deployable from GitHub or a
> similar Git provider as declarative manifests.

## Read next

- [Implementation plan](docs/planning/control-plane-plan.md) — multi-stage plan
  from governance/identity foundation through the database adapter, React/TS
  canvas, additional adapters and multi-runtime physical isolation.
- [Architecture overview](docs/domains/delivery/control-plane/architecture/overview.md) — system boundary,
  identity model, asset model, deployment lifecycle and isolation strategy.
- [Architecture index](docs/domains/delivery/control-plane/architecture/index.md) — generated D4 landing page
  with L1/L2/L3 views in Mermaid, Draw.io, PlantUML, Structurizr and Markdown.
- [Architecture decisions](docs/decisions.md) — why the control plane is a
  separate repository/sidecar, React/TypeScript, database-adapter first, and
  how user and service-principal identity are separated.
- [Agent engineering and coding standards](docs/domains/delivery/control-plane/standards/agent-coding-standards.md)
  — strict red→green→refactor TDD and stack-specific coding, security, D4 and
  review standards.
- [Generated tickets](docs/planning/tickets.md) — D4 work breakdown derived from
  the planned sidecar entities.
- [`system.arch.yaml`](system.arch.yaml) — D4 architecture source of truth.

## Core design

- **Multi-product model:** `Project` → `Workspace` → `Asset` graph with
  source/destination links and logical environments. Isolation is logical
  security segregation now, with deployment targets prepared for physical
  runtimes (multiple Kubernetes clusters or similar) later.
- **Dual identity plane:** humans use their OIDC user identity; product system
  tasks run as product-aligned **service principals** (multiple principals per
  product, such as deploy/runtime/serve). Audit records capture both
  `initiator` and `executed_as`.
- **Authorization:** OIDC **security groups** are mapped to versioned
  **project profiles** (collections of permissions). All authorization is
  enforced server-side; the React/TypeScript UI is only a projection.
- **Git-deployable projects:** projects and workspaces are represented as
  declarative manifests in GitHub or a similar Git provider
  (`contracts/project-manifest.schema.json`). Signed webhooks or polling sync a
  pinned commit, the same validation/policy/plan/apply lifecycle runs, and
  deployments record repository, commit and manifest path. Canvas edits can be
  exported as reviewable pull requests.
- **Governed deployment:** deterministic plan/apply/rollback; contracts and
  policy validation run before plans are persisted; the first adapter targets
  databases through Unity Catalog / Iceberg REST.
- **Trusted products (solving "I don't trust this data"):** every asset must
  satisfy `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST` and exposes a searchable
  product trust card with owner, contract/version, classification, lifecycle,
  freshness last-run/status, quality and gate status, health, lineage/
  provenance, Git/deployment provenance, access scope, compatibility/
  deprecation policy and support/runbook links. Publish/deploy gates fail
  closed when required trust data is missing or failing.
- **Workflow orchestration:** Flowable Open Source 8.0.0 (BPMN 2.0) is the
  process engine for approval, asset-lifecycle and policy workflows, with
  versioned process definitions, human tasks via the React inbox and external
  tasks executed by the deployment engine. Dagster remains the data-pipeline
  orchestrator; Flowable is not exposed directly to browsers.
- **Built-in observability and audit:** OTLP logs, metrics and traces plus
  immutable audit events for every mutation and deployment step.
- **D4 architecture:** own `SYS-CONTROL-PLANE` sidecar; existing platform
  services are `EXT-DATA-PLATFORM` and the OIDC provider is `EXT-IDP`.

## Repository layout

| Path | Purpose |
| :--- | :--- |
| `system.arch.yaml` | D4 sidecar — source of truth for the control-plane model |
| `docs/alembic-logo.png` | Canonical Alembic platform logo (mirrored to docs/portal/control-plane UI) |
| `docs/domains/delivery/control-plane/architecture/` | Generated D4 views and hand-written architecture overview |
| `docs/planning/` | Multi-stage plan, tasks, progress, EWP/evidence/execution and generated D4 tickets |
| `docs/domains/delivery/control-plane/security/`, `docs/domains/delivery/control-plane/operations/` | Threat model and observability/audit contract |
| `docs/domains/delivery/control-plane/standards/` | Agent engineering and coding standards |
| `contracts/` | Baseline asset/product-trust/project-manifest JSON Schemas and control-plane OpenAPI contract |
| `d4.policy.yaml` | D4 governance policy and risk-tier assignment (`high`) |
| `d4.contracts.yaml` | D4 contract references |
| `d4.agents.yaml` | Declarative governed-agent profile and approval rules |
| `runtime.yaml` | Design-baseline runtime snapshot for drift/assurance |
| `themes/anatomy.yaml` | Project D4 diagram theme (v2.11 anatomy candidate) |
| `src/`, `tests/`, `iac/` | Implementation (`src/control_plane/` bounded-context packages and `src/ui/`), tests and reference compose infrastructure |
| `templates/documents/` | D4 document/EWP/evidence/plan templates |

## D4 tooling (v2.14.0)

The D4 compiler, linter, schema and scripts are vendored in `tools/`,
`schema/` and `scripts/`. Run from the repository root:

```bash
# preflight: config, roots, annotations, theme and artifacts
python3 tools/d4_doctor.py --arch system.arch.yaml --config d4.config.yaml

# compile every declared view and the generated architecture index
python3 scripts/compile-all.py --arch system.arch.yaml --config d4.config.yaml

# regenerate the work breakdown from planned/active sidecar entities
python3 tools/d4_compile.py tickets --arch system.arch.yaml --out docs/planning/tickets.md

# governance and contract checks
python3 tools/d4.py policy validate --policy d4.policy.yaml
python3 tools/d4.py contracts validate --contracts d4.contracts.yaml --arch system.arch.yaml --check-content
python3 tools/d4.py agents validate --agents d4.agents.yaml --strict
python3 tools/d4.py runtime validate --runtime runtime.yaml --arch system.arch.yaml --contracts d4.contracts.yaml

# traceability/lint and deterministic drift checks
python3 d4_linter.py --arch system.arch.yaml --config d4.config.yaml --strict-tickets
python3 scripts/check-determinism.py --arch system.arch.yaml
python3 scripts/compile-all.py --arch system.arch.yaml --config d4.config.yaml --check
```

The sidecar remains the source of truth; never hand-edit generated `.mmd`,
`.drawio`, `.puml`, `.dsl` or `.md` artifacts under `docs/domains/delivery/control-plane/architecture/`.

## Stage 1 baseline (implemented)

The identity, authorization, audit and telemetry foundation from Stage 1 lives
in the `identity/` and `observability/` packages and exposes the baseline
`/health`, `/api/v1/me/permissions`, `/api/v1/access/check` and
`/api/v1/audit/events` endpoints.

## Bounded-context package layout

Application code lives under `src/control_plane/` and is organized by bounded
context:

- `interfaces/api/app.py` — FastAPI routes for projects/workspaces/assets,
  catalog/trust cards, deployments/plans, workflow tasks, Git sync/proposals,
  UI-managed promotion and operations;
- `core/` — settings, domain errors and bootstrap;
- `identity/` — OIDC/JWKS verification, versioned project profiles and
  server-side RBAC;
- `governance/` — contracts (`contracts/validator.py`), trust cards and
  publish/deploy gates (`trust.py`), and BPMN/Flowable workflow orchestration
  (`workflow/`);
- `delivery/` — deployment engine, planner, policy, adapters, durable worker
  and service-principal broker (`deployer/`); Git provider/manifest/proposal
  client (`git/`); and platform Deployment API promotion client (`platform/`);
- `persistence/` — PostgreSQL repository, forward/rollback migrations and SQL
  schema;
- `observability/` — immutable audit records/redaction and fail-open OTLP
  telemetry;
- `operations/` — readiness, SLO/alert configuration and backup/restore tooling;
- `secrets/` — provider-neutral `HttpSecretBrokerClient` for `secret://`
  references resolved through the platform KeyVault broker.

The React/TypeScript UI lives under `src/ui/`. Hand-written documentation is
under `docs/domains/delivery/control-plane/`; planning, evidence and decisions
remain at their governance paths under `docs/`.

Run tests (PostgreSQL integration tests use
`CONTROL_PLANE_TEST_DATABASE_URL`; if unset they try the local test database
and skip when unavailable; currently 224 backend tests pass with PostgreSQL and 145 UI Vitest tests pass):

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q
```

Migration CLI:

```bash
DATABASE_URL=postgresql://... python3 -m control_plane.persistence.migrate
```

Reference compose stack (pinned PostgreSQL 16.9 and Flowable OSS 8.0.0) lives
in [`iac/compose.yaml`](iac/compose.yaml) with secrets supplied via environment
variables.

The task breakdown and progress log are in
[`docs/planning/tasks-control-plane.md`](docs/planning/tasks-control-plane.md)
and
[`docs/planning/progress-control-plane.md`](docs/planning/progress-control-plane.md).
Threat modelling and operational contracts are in
[`docs/domains/delivery/control-plane/security/threat-model.md`](docs/domains/delivery/control-plane/security/threat-model.md) and
[`docs/domains/delivery/control-plane/operations/observability-audit-contract.md`](docs/domains/delivery/control-plane/operations/observability-audit-contract.md).

## Keyvault boundary

Credential/secret resolution uses `secret://<path>` references through the
provider-neutral `HttpSecretBrokerClient` (`secrets/broker.py`) against
the platform keyvault broker API/sidecar; OpenBao is the first backend behind
the platform broker and can be swapped without control-plane changes. No
OpenBao/provider SDK is embedded, and secret values/broker tokens are never
logged, audited or exported as telemetry (DEC-CP-012).

## Base working control-plane quick start (local reference)

Prerequisites: the sibling `../data-platform` reference stack is running so
the `data-platform_default` network provides Dex, Unity Catalog and the
KeyVault broker. Start it from a fresh data-platform checkout with:

```bash
cd ../data-platform/compose
cp .env.example .env
docker compose up -d
# one-time UC authz provisioning for platform + product principals:
bash provision-uc-authz.sh
bash verify-idp.sh
```

Then start the control plane from this repository:

```bash
cp iac/.env.example iac/.env        # local placeholders; git-ignored
bash scripts/control-plane-up.sh    # or: docker compose -f iac/compose.yaml up -d --build
```

Open the UI at <http://127.0.0.1:8101> and sign in via the platform Dex
reference user. Browser PKCE token exchange goes through the control-plane API
backchannel (`POST /api/v1/auth/oidc/token`), and the API allowlists the
reference UI origins through CORS (`CORS_ALLOWED_ORIGINS`, `DEC-CP-014`);
override both only together when changing the UI origin. (for example `alice@data-platform.local` with password `password`, whose
local Dex groups include `product-builders`; `password` is a local-only
placeholder), or use the password-grant API flow in scripts.
Other reference users: `bob@data-platform.local` (deployer),
`carol@data-platform.local` (approver), `viewer@data-platform.local` (viewer);
`admin@data-platform.local` has all local profiles. Product service-principal
clients are `product-orders-*`, `product-catalog-*` and `product-analytics-*`
with local placeholder secrets in `iac/.env.example` / data-platform
`compose/.env.example`; never reuse these placeholders outside loopback.

The repeatable live drill:

```bash
python3 scripts/control-plane-e2e.py
```

It uses real OIDC identities to create a new project, workspace, product
service-principal bindings and two linked governed database assets; records
trust observations; requests a deterministic plan; requests apply and completes
the Flowable approval task; verifies the Unity Catalog/Iceberg tables,
governance properties and runtime SELECT grants; records a post-deployment
trust observation and checks the catalog trust card; requests and approves a
rollback; verifies tables and the empty namespace are removed; and deletes the
project metadata. Use `--keep` to retain project metadata, `--project`,
`--schema`, and `--api-url`/`--dex-url`/`--uc-url` for other names/ports.

Tear down the control-plane stack (and optionally its PostgreSQL volume):

```bash
bash scripts/control-plane-down.sh             # stop/remove containers
bash scripts/control-plane-down.sh --volumes   # also remove metadata/audit volume
```

`iac/compose.yaml` runs PostgreSQL 16.9, Flowable OSS 8.0.0, the API, the
deployer worker, a one-shot `bootstrap` container (migrations + profile sync +
bundled BPMN definitions) and the built UI. API/deployer join the external
`data-platform_default` network; local OIDC/UC/keyvault/product-principal
endpoints are configured through environment variables. Local env credential
fallbacks are development-only; point `SECRET_BROKER_URL` at the platform
KeyVault broker once `control-plane/service-principals/*` secrets are seeded.
The API/deployer authenticate secret broker calls with an OIDC
client-credentials bearer token for the configured service principal
(`svc-control-plane` by default); tokens and values are never logged or
returned in errors.

## Source connections and pipeline ingestion

Workspace source connections are registered through the UI/API with host,
database, schema, username and a `secret://` reference only
(`/api/v1/workspaces/{workspaceId}/source-connections`). Validation and table
discovery resolve through the KeyVault broker and fail closed with redacted
errors. Pipeline assets expose Dagster orchestrator/job/schedule/engine/inputs/
outputs and can be triggered through
`/api/v1/workspaces/{workspaceId}/assets/{assetId}/ingestion-runs` with a
durable, audited run history. Asset authoring/edit includes full metadata,
contract/trust and kind-specific configuration; canvas links send clean
contract payloads.

## Transformation trigger

Workspace Silver/Gold transformations are triggered through
`POST /api/v1/workspaces/{workspaceId}/transformations` (`target: silver|gold`,
optional rationale) or the Workspace **Transformations** dialog. The API
launches the platform-owned `zava_silver_transformation` /
`zava_gold_transformation` Dagster jobs and stores durable run history with
audit attribution. No arbitrary SQL or user job code is executed.

## Report definitions and query preview

Report assets support governed `dataset`, `metrics`, `dimensions`, `filters`
and `panels` in addition to `semanticModel`, `refreshSchedule`, `format`,
`audience` and `query`. The report dialog previews/validates generated Cube SQL
before deployment, rejects Bronze/Silver datasets, and deploys real Grafana
data panels/filter variables or Metabase questions against the registered Cube
semantic model.

## Git provider credentials

Repository bindings store an optional `credentialsRef` (UI **Credentials
reference**, default `secret://control-plane/git/forgejo/token`) and resolve it
only through the authenticated KeyVault broker. Local `control-plane-up.sh`
seeds `control-plane/git/forgejo/token` from `GIT_FORGEJO_TOKEN`; proposals fail
closed with `secret_unavailable` if the reference is missing.

## Run history reconciliation

Ingestion and transformation run history list endpoints reconcile
`triggered`/`running` records with the authoritative Dagster run outcome
(`success`/`failed`) and persist the transition; reads fail open if Dagster is
unavailable and failure errors stay redacted.

## Next steps

1. Stage 6 (`CP-T-060`): remaining asset adapters (stream/logging/report/web/
   pipeline/component/agent-tool) following the same plan/apply/rollback
   service-principal/audit/telemetry/trust-gate contract.
2. Stage 7 (`CP-T-070`): physical deployment targets/multi-runtime isolation.
3. Stage 8 (`CP-T-080`): operational hardening, backup/restore, rotation,
   runbooks and release evidence; coordinate platform-side OTLP dashboards,
   automated trust/lineage observation feeds and production OpenBao hardening.

## License

MIT — see [LICENSE](LICENSE).
