# Observability and Audit Contract

**System:** `SYS-CONTROL-PLANE` · **Status:** implemented through Stage 8 operational hardening
**Related:** [Threat model](../security/threat-model.md) ·
[Architecture overview](../architecture/overview.md) ·
[Implementation plan](../../../../planning/control-plane-plan.md) ·
Cross-project platform requirements (`data-platform` repo `docs/evidence/control-plane-integration.md`)

## 1. Purpose

This contract defines what the control plane emits for every request,
authorization decision, mutation, trust observation and workflow step, how it
is correlated and redacted, which failures are fail-open or fail-closed, and
the SLOs/retention targets used for dashboards and alerts.

## 2. Audit event contract

Every mutation, permission denial, workflow transition, trust snapshot,
deployment request and accepted webhook writes an immutable audit event
(`event_version: "1.0"` in JSONL/memory stores; PostgreSQL `audit_events`
table has an append-only trigger).

Required fields:

| Field | Meaning |
| :--- | :--- |
| `event_version` | Contract version (`1.0`). |
| `event_id` | Unique event ID (`evt-...`). |
| `timestamp` | UTC ISO 8601 timestamp (`Z`). |
| `service`, `environment` | Emitting service (`control-plane-api`) and environment. |
| `action` | Dotted action name, e.g. `asset.created`, `authorization.denied`, `workflow.task.completed`, `git.project.synced`. |
| `resource` | `{"type": "...", "id": "..."}` identifying the affected object. |
| `outcome` | `success`, `failed`, `denied`, `rejected` (or equivalent explicit result). |
| `initiator` | `{"subject": "...", "kind": "user" | "service_principal"}` — the acting identity. |
| `executed_as` | `{"subject": "...", "kind": "user" | "service_principal"}` — the identity that executed the system action (differs from initiator for product service-principal execution). |
| `project_profiles` | Versioned profiles granting access: `[{"name": "...", "version": "..."}]`. |
| `rationale` | Human/request rationale when supplied; required for task rejection. |
| `correlation_id` | Caller-supplied `X-Correlation-ID` (validated charset/length) or generated correlation ID; propagated to telemetry and workflow metadata. |
| `metadata` | Structured, redacted context (IDs, statuses, contract/definition versions, error summaries). Never tokens, credentials, cookies, raw headers or PII. |

Implemented action vocabulary (non-exhaustive): `project.created`,
`project.rejected`, `workspace.created`, `asset.created`, `asset.updated`,
`asset.rejected`, `asset.update_conflict`,
`trust.snapshot.recorded`, `deployment.requested`,
`workflow.definition.deployed`, `workflow.definition.deploy_failed`,
`workflow.process.started`, `workflow.process.failed`,
`workflow.task.completed`, `workflow.task.failed`, `workflow.task.claimed`, `workflow.task.unclaimed`,
`workflow.external_task.completed`, `workflow.external_task.failed`,
`git.project.synced`, `git.project.sync_failed`,
`git.project.sync_rejected`, `git.webhook.accepted`,
`git.project.canvas_pr_opened`, `git.project.canvas_pr_failed`,
`authorization.denied`, `deployment_target.created`, `deployment_target.updated`, `deployment_target.smoke_passed`, `deployment_target.smoke_failed`, `workspace.target.changed`, `cross_workspace_link.requested`, `cross_workspace_link.approved`, `cross_workspace_link.rejected`, `operations.break_glass.activated`, `operations.break_glass.closed`, `operations.secret_rotation.recorded`, `operations.drill.recorded`, `git.repository.bound`, `git.proposal.created`, `git.proposal.failed`, `git.proposal.status_refreshed`, `project.version.created`, `project.promotion.requested`, `project.promotion.approved`, `project.promotion.rejected`, `project.promotion.failed`.

### Redaction rules

- Keys matching token/secret/password/authorization/api_key/credential/cookie/
  private_key/client_secret are replaced with `[REDACTED]` recursively.
- String values beginning with `Bearer ` are replaced with `[REDACTED]`.
- Manifests/assets reject inline secret-like fields; only `*_ref` secret-store
  reference names are allowed.
- Snapshot metadata is rejected if secret-like keys/values are present and
  redacted via the audit redactor before storage.
- Provider/Flowable credentials are read from environment variables only and
  are never placed in principal objects, API responses, audit metadata or
  exception details.

### Immutability, retention and access

- PostgreSQL `audit_events` rejects `UPDATE` and `DELETE` with a trigger
  (`control_plane_audit_immutable`); the table is indexed by time and action.
- The JSONL and memory stores expose append/list only and are intended for
  local/test use; production uses PostgreSQL.
- `GET /api/v1/audit/events` requires the `audit.read` permission (approver and
  platform-admin profiles).
- Production retention target: 400 days hot in PostgreSQL plus 7-year immutable
  archive export (WORM object storage). Retention/archive automation is a
  production hardening follow-up; no automatic deletion is implemented now.

## 3. OTLP telemetry contract

Transport: OTLP/HTTP JSON to the platform collector
(`OTEL_EXPORTER_OTLP_ENDPOINT`, default `http://otel-collector:4318`), paths
`/v1/logs`, `/v1/metrics` and `/v1/traces`.

Resource attributes:

- `service.name` (`control-plane-api`), `service.namespace` (`data-platform`),
  `service.instance.id` (PID), `d4.arch_id` (`SYS-CONTROL-PLANE.CNT-API`),
  `telemetry.sdk.name` and `telemetry.sdk.language`.

Request telemetry (fail-open middleware, implemented):

- **Traces:** span `"<METHOD> <route>"` with `http.method`,
  `http.route`, `http.status_code`; status `ERROR` for `5xx`.
- **Logs:** `"<METHOD> <route> <status>"` with same attributes plus
  `http.duration_ms`; severity `ERROR` on `5xx`.
- **Metrics:** gauge `http.server.request.duration` (unit `ms`) with
  `http.method`, `http.route`, `http.status_code`.

Audit telemetry (implemented): each audit event also emits a log with
`kind=audit` and attributes `audit.event_id`, `audit.outcome`,
`audit.initiator`, `audit.initiator.kind`, `audit.executed_as`,
`audit.executed_as.kind`, `audit.correlation_id`, `audit.resource.type`,
`audit.resource.id`. Secrets/tokens are never included.

Planned metric names (to be emitted as deployment/trust/adapter workers land):

| Metric | Unit | Attributes | Purpose |
| :--- | :--- | :--- | :--- |
| `auth.denied.count` | `1` | `permission`, `principal.kind` | Authorization denial rate. |
| `auth.error.count` | `1` | `code` | Invalid token/JWKS outage rate. |
| `audit.events` | `1` | `action`, `outcome` | Audit event volume by action. |
| `trust.snapshot.age` | `s` | `asset.kind`, `freshness_status` | Observation freshness. |
| `trust.gate.blocked` | `1` | `action`, `deployment_gate`, `reason` | Publish/deploy gate blocks. |
| `git.sync.duration` | `ms` | `provider`, `action`, `status` | Manifest sync latency/outcome. |
| `git.webhook.rejected` | `1` | `provider`, `reason` | Signature/replay rejection. |
| `deployment.request.duration` | `ms` | `action`, `status` | Deployment request handling. |
| `deployment.plan.duration` | `ms` | `workspace` | Planner duration (Stage 4). |
| `deployment.apply.duration` | `ms` | `adapter`, `status` | Apply/rollback duration (Stage 4). |
| `workflow.task.completed` | `1` | `process.key`, `decision` | Human approval outcomes. |
| `workflow.task.wait` | `s` | `process.key`, `status` | Task wait time. |
| `workflow.approval.plan_bound` | `1` | `process.key`, `decision`, `plan_matches` | Approval bound to/validated against reviewed plan hash. |
| `adapter.call.duration` | `ms` | `adapter`, `operation`, `status`, `asset_id` | Database (`unity_catalog`), stream (`kafka_apicurio`), logging (`grafana_logging`), report (`grafana_metabase`), web (`supabase_web`), pipeline (`supabase_dagster_pipeline`), component (`portainer_component`) and agent tool (`supabase_agent_tool`) adapter latency. |
| `secret.resolve.duration` | `ms` | `provider`, `status`, `namespace` | Keyvault broker resolution latency/errors (platform broker). |

## 4. Fail-open and fail-closed rules

| Capability | Rule | Expected operator signal |
| :--- | :--- | :--- |
| OIDC/JWKS/token validation | Fail closed: invalid/missing token 401, IdP/JWKS error 503. | `auth.error.count`, `http 5xx` alert. |
| Permission/profile decision | Fail closed: 403 and audited `authorization.denied`. | Denial rate by permission/profile. |
| Contract/trust validation and publish/deploy gates | Fail closed: 422/blocked; unknown/stale/failing signals never coerced to healthy. | `trust.gate.blocked`, audit failure events. |
| Audit persistence | Fail closed: a required action must not succeed without its audit record (DB errors propagate). | Audit write errors/DB alarms. |
| OTLP export | Fail open: bounded async queue (2048), collector outage/timeout drops rather than blocking requests; disabled endpoint returns false silently. | Collector gap alerts, queue drop metric planned. |
| Git webhook signature/replay | Fail closed: unconfigured secret 503, invalid/missing signature 401, replay 403, unconfigured repo 422. | `git.webhook.rejected`, audit rejection logs. |
| Git manifest fetch/import | Fail closed: provider errors 503/404/502; pinned SHA required; validation failure 422 with failed sync record; no partial import. | `git.project.sync_failed`, audit. |
| Flowable outage/error | Fail closed: 503/502; approval-required deployment marked `failed`, never auto-approved. | `workflow.process.failed`, deployment failed alert. |
| Trust card read model | Last-known snapshot returned with explicit `stale`/`unknown` and `untrusted`/`draft`; no invented health. | Stale/unknown card ratio alert. |
| Keyvault secret broker | Fail closed on broker/provider/authorization errors; resolved references audited without secret values; telemetry/audit never include tokens or values. | Platform broker `secret.resolved`/`keyvault.resolves` events; control-plane `secret_unavailable` errors and audit metadata reference paths. |
| Kafka/Apicurio stream adapter | Fail closed on broker/registry errors or authorization; topic config/schema changes are plan-bound and audited; partition shrinkage rejected; rollback restores prior observed state. | `adapter.call.duration{adapter="kafka_apicurio"}`, `deployment.step.*` audit events, failed job alerts. |
| Logging sink adapter | Fail closed on malformed dataset/filter, Kafka or Grafana errors/authorization; topic retention/dashboard changes are plan-bound and audited; rollback restores prior topic settings and removes created dashboards. | `adapter.call.duration{adapter="grafana_logging"}`, `deployment.step.*` audit events, failed job alerts. |
| Report adapter | Fail closed on malformed report config, missing question query, or Grafana/Metabase errors/authorization; dashboard/question changes are plan-bound and audited; rollback restores/removes resources without credential leakage. | `adapter.call.duration{adapter="grafana_metabase"}`, `deployment.step.*` audit events, failed job alerts. |
| Web/pipeline/agent-tool storage adapters | Fail closed on malformed config or Supabase/Dagster errors/authorization; bucket/object manifests and Dagster job validation are plan-bound and audited; rollback restores/removes storage resources. | `adapter.call.duration{adapter="supabase_web,supabase_dagster_pipeline,supabase_agent_tool"}`, `deployment.step.*` audit events. |
| Component adapter | Fail closed on malformed component config or Portainer/Docker errors/authorization; container create/start/replace/delete is plan-bound and audited; credentials never logged. | `adapter.call.duration{adapter="portainer_component"}`, `deployment.step.*` audit events. |
| Deployment targets and cross-workspace links | Fail closed on unhealthy physical target, capability mismatch, quota overrun or missing/insufficient cross-workspace approval; target/link changes audited with secret references only. | Audit `deployment_target.*`, `workspace.target.changed`, `cross_workspace_link.*`; target health status. |
| Operational readiness / SLO / recovery | `/ready` fails closed (503) when PostgreSQL, Flowable or OIDC/JWKS is unhealthy; operations APIs require `operations.manage`/`operations.read`, reject inline secrets, audit break-glass/rotation/drill actions and never bypass identity/RBAC; worker heartbeat staleness is surfaced in operations status. | Public `/ready`, OTLP request metrics, `worker_heartbeats`, audit `operations.*`; `config/operations/operations.yaml` alert rules. |

## 5. SLOs and alerting

Machine-readable SLOs, owner/on-call metadata and alert rules live in
`config/operations/operations.yaml` (validated against
`CONTRACT-CONTROL-PLANE-OPERATIONS`); `GET /api/v1/operations/status` exposes
the validated definitions plus live readiness, worker heartbeats and recent
operational actions to `operations.read` principals. Runbooks are under
`docs/domains/delivery/control-plane/operations/runbooks/`.

| SLO | Target (monthly) | Measurement |
| :--- | :--- | :--- |
| API availability (`/health` and authenticated control-plane reads) | 99.9% | OTLP request metrics / synthetic probe. |
| Non-deployment API latency p95 | < 500 ms | `http.server.request.duration`. |
| Authorization correctness | 100% of protected routes deny anonymous/wrong-profile requests | Security regression suite + audit triage. |
| Audit completeness | 100% of mutations/workflow/webhook events recorded; 0 update/delete | Tests + DB trigger + audit reconciliation job (planned). |
| Publish/deploy trust gate safety | 0 deployments approved/published from unknown/stale/failing signals when gate blocks | Gate tests + audit/gate metrics review. |
| Workflow approval integrity | 100% of apply/rollback requests either approved by a human task or fail closed on outage | Workflow tests + audit correlation. |
| Telemetry export timeliness (planned collector SLO) | ≥ 99% of events delivered within 60 s; bounded drop budget < 1% | Collector metrics (platform side). |
| Trust observation freshness | Published catalog products within declared SLA with fresh observations; unknown/stale flagged | `trust.snapshot.age`, freshness status metrics. |

Alerts (routed to the platform alert path, `platform-alerts`):

1. Auth error/denial spike (5xx from JWKS/IdP, 401/403 rate above baseline).
2. Audit write failures or trigger violations.
3. Git webhook signature/replay rejections spike or repeated sync failures.
4. Flowable unavailable / approval task backlog beyond threshold.
5. Deployment failure/rollback rate and stuck `applying`/`awaiting_approval`.
6. Trust cards with `unknown`/`stale` observations beyond SLA for published products.
7. OTLP collector ingest gap or dropped telemetry queue (fail-open budget breach).
8. Deployer worker heartbeat stale or backup/restore verification failed.
9. Break-glass activation/closure and secret/key rotation actions triage.

## 5.1 Readiness probes and recovery drills

- `GET /health` is a liveness response; `GET /ready` checks PostgreSQL,
  Flowable `/management/engine` and OIDC/JWKS and returns `503` with per-dependency
  status when any critical dependency is unhealthy (no secrets or DSNs included).
- Deployer workers upsert `worker_heartbeats` every poll loop; operations status
  marks heartbeats older than the configured threshold as stale.
- Backup/restore verification uses `pg_dump` custom format plus `pg_restore`
  into a scratch database, compares schema migrations and metadata table counts,
  confirms restored audit immutability, and records the drill through the
  audited operations API. Actual dump files are temporary and never committed.

## 6. Correlation and evidence

- `X-Correlation-ID` accepted on requests when it matches
  `[A-Za-z0-9._:-]{1,128}`; otherwise a generated `corr-...` ID is used.
- Audit, workflow process/task metadata and deployment records carry the same
  correlation IDs and process-definition version numbers so an approval can be
  traced to the plan, deployment, Git commit and actor identities.
- `docs/planning/tasks-control-plane.md` and EWP/evidence artifacts reference the
  test commands proving these controls; the data-platform collector requirements
  are recorded in the platform repo `docs/evidence/control-plane-integration.md`
  and `DEC-DP-029`.
