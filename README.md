# Data Platform Control Plane

A multi-product control plane for defining, governing and deploying governed
data products and platform assets. Product teams compose assets on a
drag-and-drop workspace canvas — databases, streams, logging, reports, web
interfaces, pipelines, components and agent tools — while identity, policy,
contracts, audit and observability are enforced by the control plane from the
first API call.

> **Status:** Stage 0 governance baseline and Stage 1/Stage 2 substrate are
> implemented under `src/control_plane/` (v0.2.0): OIDC/RBAC/audit/OTLP,
> PostgreSQL schema/migrations, governed asset graph and catalog/trust cards,
> Git manifest sync with signed webhooks and canvas PR export, and Flowable
> BPMN workflow adapter/task API. Canvas UI, deployment engine/adapters and
> physical targets remain `planned` for later stages. Projects are designed to
> be deployable from GitHub or a similar Git provider as declarative manifests.

## Read next

- [Implementation plan](docs/planning/control-plane-plan.md) — multi-stage plan
  from governance/identity foundation through the database adapter, React/TS
  canvas, additional adapters and multi-runtime physical isolation.
- [Architecture overview](docs/architecture/overview.md) — system boundary,
  identity model, asset model, deployment lifecycle and isolation strategy.
- [Architecture index](docs/architecture/index.md) — generated D4 landing page
  with L1/L2/L3 views in Mermaid, Draw.io, PlantUML, Structurizr and Markdown.
- [Architecture decisions](docs/decisions.md) — why the control plane is a
  separate repository/sidecar, React/TypeScript, database-adapter first, and
  how user and service-principal identity are separated.
- [Agent engineering and coding standards](docs/standards/agent-coding-standards.md)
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
| `docs/architecture/` | Generated D4 views and hand-written architecture overview |
| `docs/planning/` | Multi-stage plan, tasks, progress, EWP/evidence/execution and generated D4 tickets |
| `docs/security/`, `docs/operations/` | Threat model and observability/audit contract |
| `docs/standards/` | Agent engineering and coding standards |
| `contracts/` | Baseline asset/product-trust/project-manifest JSON Schemas and control-plane OpenAPI contract |
| `d4.policy.yaml` | D4 governance policy and risk-tier assignment (`high`) |
| `d4.contracts.yaml` | D4 contract references |
| `d4.agents.yaml` | Declarative governed-agent profile and approval rules |
| `runtime.yaml` | Design-baseline runtime snapshot for drift/assurance |
| `themes/default.yaml` | Project D4 diagram theme |
| `src/`, `tests/`, `iac/` | Implementation (`src/control_plane/` subpackages), tests and reference compose infrastructure |
| `templates/documents/` | D4 document/EWP/evidence/plan templates |

## D4 tooling (v2.6.0)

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
`.drawio`, `.puml`, `.dsl` or `.md` artifacts under `docs/architecture/`.

## Stage 1 baseline (implemented)

The identity, authorization, audit and telemetry foundation from Stage 1 lives
in the `identity/` and `observability/` packages and exposes the baseline
`/health`, `/api/v1/me/permissions`, `/api/v1/access/check` and
`/api/v1/audit/events` endpoints.

## Stage 2 substrate (implemented)

Package layout under `src/control_plane/`:

- `api/app.py` — FastAPI routes for projects/workspaces/assets, catalog and
  trust cards, trust snapshot ingestion, deployments, workflow definitions/
  tasks, Git manifest sync and signed webhooks;
- `core/` — settings and domain errors;
- `identity/` — `oidc.py` OIDC/JWKS verification, `profiles.py` versioned
  project profiles, `rbac.py` server-side authorization;
- `observability/` — immutable audit records/redaction and fail-open OTLP
  telemetry;
- `contracts/validator.py` — asset/product-trust/project-manifest JSON Schema
  validation, graph checks and inline-secret rejection;
- `domain/trust.py` — explicit freshness/quality/health statuses, trust cards,
  catalog filters and fail-closed publish/deploy gates;
- `persistence/` — PostgreSQL repository, forward/rollback migrations, SQL
  schema and migration CLI;
- `workflow/` — BPMN subset validator, versioned definitions, Flowable REST/
  external-worker adapter and approval/task workflow service;
- `git/` — Git provider REST adapter, manifest sync, signed webhook handling
  and canvas pull-request export.

Run tests (PostgreSQL integration tests use
`CONTROL_PLANE_TEST_DATABASE_URL`; if unset they try the local test database
and skip when unavailable):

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
[`docs/security/threat-model.md`](docs/security/threat-model.md) and
[`docs/operations/observability-audit-contract.md`](docs/operations/observability-audit-contract.md).

## Next steps

1. Stage 3: kind-specific asset schemas/fixtures and publish/deploy gate
   coverage across all asset kinds (`CP-T-030`).
2. Live Flowable container smoke/drill and React task inbox/workflow timeline
   (`CP-T-042` remainder, `CP-T-050`).
3. Stage 4: deterministic deployment engine, database adapter (Unity
   Catalog/Iceberg REST) and rollback (`CP-T-040`).
4. Coordinate platform-side OIDC group claims/product principals, OTLP
   dashboards and UC/trust observation adapter with `data-platform`; continue
   per [the plan](docs/planning/control-plane-plan.md).

## License

MIT — see [LICENSE](LICENSE).
