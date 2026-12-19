# Progress Log: PLAN-CONTROL-PLANE-01

**Related:** [Plan](control-plane-plan.md) · [Tasks](tasks-control-plane.md) · [Architecture](../architecture/overview.md) · [Decisions](../decisions.md) · [D4 tickets](tickets.md)

**Subject:** PLAN-CONTROL-PLANE-01
**Rule:** Add a dated entry at the end of every work session. Newest entry at
the top. Never delete entries; corrections are new entries referencing the old one.

---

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
- [x] `CP-T-016` — Cross-project data-platform D4/docs integration complete: `EXT-CONTROL-PLANE` and planned OIDC/OTLP/UC flows in `data-platform/system.arch.yaml`; `docs/spikes/control-plane-integration.md`, `DEC-DP-029`, status/operations docs and regenerated views/checks in `data-platform`.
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
