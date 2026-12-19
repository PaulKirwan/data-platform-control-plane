# Data Platform Control Plane

A multi-product control plane for defining, governing and deploying governed
data products and platform assets. Product teams compose assets on a
drag-and-drop workspace canvas — databases, streams, logging, reports, web
interfaces, pipelines, components and agent tools — while identity, policy,
contracts, audit and observability are enforced by the control plane from the
first API call.

> **Status:** Stage 0 design foundation in progress. The architecture sidecar,
> rendered views, baseline contracts, governance policy, agent profile and
> implementation plan are in the repository; all control-plane components are
> `planned` until implementation starts. Projects are designed to be deployable
> from GitHub or a similar Git provider as declarative manifests.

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
- **Built-in observability and audit:** OTLP logs, metrics and traces plus
  immutable audit events for every mutation and deployment step.
- **D4 architecture:** own `SYS-CONTROL-PLANE` sidecar; existing platform
  services are `EXT-DATA-PLATFORM` and the OIDC provider is `EXT-IDP`.

## Repository layout

| Path | Purpose |
| :--- | :--- |
| `system.arch.yaml` | D4 sidecar — source of truth for the control-plane model |
| `docs/architecture/` | Generated D4 views and hand-written architecture overview |
| `docs/planning/` | Multi-stage plan and generated D4 tickets |
| `contracts/` | Baseline asset/product-trust/project-manifest JSON Schemas and control-plane OpenAPI contract |
| `d4.policy.yaml` | D4 governance policy and risk-tier assignment (`high`) |
| `d4.contracts.yaml` | D4 contract references |
| `d4.agents.yaml` | Declarative governed-agent profile and approval rules |
| `runtime.yaml` | Design-baseline runtime snapshot for drift/assurance |
| `themes/default.yaml` | Project D4 diagram theme |
| `src/`, `tests/`, `iac/` | Implementation, tests and infrastructure roots |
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

## Next steps

1. Finish Stage 0: threat model, observability contract, EWP/evidence/execution
   baseline and `d4 assure`/conformance CI gate.
2. Start Stage 1: OIDC user authentication, security-group → project-profile
   authorization, product service-principal bindings and audit/OTLP baseline.
3. See [the plan](docs/planning/control-plane-plan.md) for the complete staged
   gates and acceptance criteria.

## License

MIT — see [LICENSE](LICENSE).
