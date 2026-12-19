# Progress Log: PLAN-CONTROL-PLANE-01

**Related:** [Plan](control-plane-plan.md) · [Tasks](tasks-control-plane.md) · [Architecture](../architecture/overview.md) · [Decisions](../decisions.md) · [D4 tickets](tickets.md)

**Subject:** PLAN-CONTROL-PLANE-01
**Rule:** Add a dated entry at the end of every work session. Newest entry at
the top. Never delete entries; corrections are new entries referencing the old one.

---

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

- [x] `CP-T-001` — Threat model (`docs/security/threat-model.md`) covering token theft/replay, spoofed Git webhooks, confused deputy, trust-card staleness, partial apply, secret leakage, RBAC escalation, BPMN/manifest abuse, audit tamper and telemetry leakage; observability/audit contract (`docs/operations/observability-audit-contract.md`) with event fields, redaction, OTLP metrics/traces, SLOs, retention and fail-open/closed rules; linked from architecture overview, plan and docs index.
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
