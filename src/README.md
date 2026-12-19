# Source

Application code lives under `src/control_plane/` in focused subpackages:

```text
src/control_plane/
├── api/             FastAPI composition root and HTTP routes (`app.py`)
├── core/            Settings and structured domain errors
├── identity/        OIDC/JWKS verification, project profiles and RBAC
├── observability/   Immutable audit records and fail-open OTLP telemetry
├── contracts/       JSON Schema validation for assets, trust and manifests
├── domain/          Product trust cards, statuses and publish/deploy gates
├── persistence/     PostgreSQL repository, migrations and SQL files
├── workflow/        BPMN subset, Flowable REST adapter, workflow service and definitions
└── git/             Git provider REST adapter, manifest sync, signed webhooks and canvas PRs
```

Tests live under `tests/`; cross-cutting behavioural tests are grouped by
subsystem (`test_identity.py`, `test_rbac.py`, `test_contracts.py`,
`test_trust.py`, `test_migrations_postgres.py`, `test_repository_postgres.py`,
`test_flowable.py`, `test_workflows.py`, `test_git_sync.py` and
`test_api_stage2.py`).

Annotate active components and flows with:

```text
@arch-id: <SYS-NAME.CNT-NAME.CMP-NAME>
@arch-rel: <REL-API-EXTERNAL-01>
```

Use `ArchID = "<SYS-NAME.CNT-NAME>"` for IaC resources.
