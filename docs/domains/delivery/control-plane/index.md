# Alembic Control Plane

The control plane is the governance, Git proposal and UI-managed promotion
surface for Alembic projects, delivered as the **Delivery & Deployment** domain
in the shared platform documentation. It owns projects, workspaces, assets,
approval workflows, audit and promotion records, while the platform hosts the
shared deployment engine and executes Deployment API requests.

## Start here

- [Architecture overview](architecture/overview.md) — system boundary, containers and multi-product model
- [Generated D4 architecture views](architecture/index.md) — L1 context, L2 containers and L3 component views
- [Decisions](../../../decisions.md) — control-plane architecture decision log
- [Threat model](security/threat-model.md) — security boundaries and controls
- [Observability and audit contract](operations/observability-audit-contract.md) — audit fields, metrics, SLOs and redaction
- [Operations runbooks](operations/runbooks/README.md) — API, deployer worker, PostgreSQL, Flowable and identity recovery
- [Agent engineering and coding standards](standards/agent-coding-standards.md) — coding and D4 governance rules
- [Implementation plan](../../../planning/control-plane-plan.md) and [tasks](../../../planning/tasks-control-plane.md)

## Delivery flows

- **Git-managed projects:** the control plane binds a project to its external
  Git repository, creates reviewable branches/commits/pull requests and tracks
  pipeline/drift status; the project pipeline calls the platform Deployment API.
- **UI-managed projects:** the control plane stores immutable versions, computes
  promotion diffs, requires separation-of-duties approval and calls the platform
  Deployment API for environment promotion and rollback.

Project repositories, manifests and credentials remain outside the core
repositories. Secrets are environment or `secret://` references only and are
never exposed to the browser or logs.
