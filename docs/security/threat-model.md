# Control-Plane Threat Model

**System:** `SYS-CONTROL-PLANE` · **Status:** baseline reviewed for Stage 0–2
**Related:** [Architecture overview](../architecture/overview.md) ·
[Implementation plan](../planning/control-plane-plan.md) ·
[Observability and audit contract](../operations/observability-audit-contract.md)

## 1. Scope and trust boundaries

The control plane defines governed data-product assets, brokers product
service-principal identities and deploys approved changes onto
`EXT-DATA-PLATFORM`. It is a privileged path and is treated as a high-risk
system by `d4.policy.yaml`.

Trust boundaries cross:

1. **User/browser ↔ `CNT-API`/`EXT-IDP`** — OIDC Authorization Code + PKCE public client, bearer tokens, role projection only; no service-principal secrets in browser.
2. **`CNT-API` ↔ `EXT-IDP`** — JWKS discovery, signature/issuer/audience/expiry
   validation, security-group claims.
3. **`EXT-GIT` ↔ `CNT-API`/`CMP-GITSYNC`** — signed webhooks, provider REST
   calls, pinned commit manifests and canvas pull requests.
4. **`CNT-API` ↔ `CNT-DB`** — privileged metadata, audit, trust snapshots and
   workflow correlation state.
5. **`CNT-DEPLOYER` ↔ `EXT-DATA-PLATFORM`** — product service-principal tokens
   and Unity Catalog/Iceberg REST operations.
6. **`CNT-API`/`CNT-WORKFLOW` ↔ Flowable engine** — REST process/task/external
   worker APIs; no direct browser access to Flowable UI/IDM.
7. **`CNT-API`/`CNT-DEPLOYER` → OTLP collector** — telemetry and audit export
   (fail-open) versus audit persistence (fail-closed).
8. **`CNT-DEPLOYER`/`CNT-API` → platform keyvault broker → OpenBao** — secret
   resolution uses provider-neutral `secret://` references through the platform
   broker API/sidecar; OpenBao is never called directly by control-plane code
   and the broker provider is swappable behind that contract (DEC-CP-012).

## 2. Assets to protect

- OIDC bearer tokens and product service-principal client credentials.
- Git provider credentials, webhook secrets and connection references.
- Project/workspace topology, asset trust cards, contracts and project
  profiles.
- Deployment plans, approvals, workflow state and rollback checkpoints.
- Immutable audit records and correlation IDs.
- Control-plane metadata store and the platform resources it can mutate.

Secrets and customer data must never appear in project manifests, browser
storage, docs, the D4 sidecar, git history, logs or telemetry attributes.

## 3. Threat register

| ID | Threat and vector | Impact | Mitigations (current / planned) | Verification / detection | Residual risk |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TM-01** Token theft or replay | Stolen user/service token replayed against API or workflow endpoints. | Unauthorized reads/approvals/deployments. | Signature, issuer, audience, expiry, allowed-algorithm and `kid` validation via JWKS; fail-closed 401/503; no raw tokens retained on `Principal`, logs or audit; short-lived tokens and audience scoping at IdP (platform follow-up); service principals separate from human tokens; future TLS/mTLS on reference network. | `tests/test_identity.py`, `test_app.py`; audit authorization denials and auth-failure metrics; token redaction tests. | Token theft within its lifetime cannot be revoked by the API without IdP revocation; mitigated by short TTL and least-privilege profiles. |
| **TM-02** Spoofed/replayed Git webhook | Attacker posts unsigned, forged or replayed push/PR events to enqueue trusted syncs. | Untrusted manifests or deployment provenance spoofing. | HMAC-SHA256 signature verification over raw body with constant-time compare; missing secret fails closed (503); malformed signature rejected (401); mandatory delivery ID with persisted unique receipt (replay → 403); repository must be registered in `git_connections` with its manifest path; webhook only enqueues a commit-pinned sync, never imports directly; provider fetch still pins SHA and validates contracts. | `tests/test_git_sync.py`, `test_api_stage2.py`; audit `git.webhook.accepted` and rejection metrics; signature-failure alarm. | Compromise of webhook secret; rotate via secret store; replay of a delivery before receipt commit is narrowed by unique constraint and transaction. |
| **TM-03** Confused deputy / service-principal abuse | A user or product worker causes a privileged service principal to act outside its project/profile scope or impersonates a human. | Privilege escalation, cross-product data access or deployment. | Server-side OIDC security-group → project-profile authorization only; no client-side authority; separate `initiator` vs `executed_as` on every audit/workflow event; product principals scoped per project/profile; project/workspace access checks use required profile permissions; credential tokens are backend-only and never returned by API; future per-product IdP clients and UC grants. | `tests/test_rbac.py`, `test_api_stage2.py`, `test_workflows.py`; audit review of `executed_as`; denied-permission metrics. | Shared platform IdP clients until Dex per-product principals land; compensating project-profile and UC grant scoping. |
| **TM-04** Trust-card staleness / false confidence | Missing, stale or failing freshness/quality/health/lineage data is presented as healthy or trusted. | Users trust bad data; unsafe deploy/publish. | Trust cards compute fresh/stale/unknown, passing/failing/unknown and healthy/degraded/unhealthy/unknown explicitly from latest snapshot + SLA; missing observations are `unknown`; `trustStatus` degrades to `draft`/`untrusted`; publish/deploy gates fail closed on unknown/stale/failing signals unless the declared `warn-only` quality gate permits observed failures; snapshots store source timestamps; latest snapshot query is deterministic. | `tests/test_trust.py`, `test_api_stage2.py`; audit `trust.snapshot.recorded`; stale/unknown card alerts; gate-blocked metrics. | Observation pipeline in `data-platform` is a follow-up; until connected, published products correctly show unknown/untrusted rather than false confidence. |
| **TM-05** Deployment partial apply | Crash, timeout or engine outage mid-apply leaves platform resources half-deployed or auto-approved. | Inconsistent state or unauthorized deployment. | Deterministic plan hashes and durable deployment records; apply/rollback requires Flowable approval with human task; workflow start outage marks deployment `failed` and returns 503, never auto-approves; workflow/deployment/audit correlation IDs; external tasks only complete after handler success and fail to retry on error; planned idempotent adapter operations and rollback checkpoints (Stage 4); PostgreSQL transactions for metadata/manifest import. | `tests/test_workflows.py`, `test_repository_postgres.py`; audit workflow/deployment events; deployment failure/rollback alarms. | Adapter-level partial state handling lands with CP-T-040; current substrate prevents silent metadata/approval bypass and records failure explicitly. |
| **TM-06** Secret leakage | Secrets embedded in manifests, API payloads, logs, telemetry, browser or docs. | Credential compromise. | Manifest/asset contract validation rejects inline secret-like keys/values unless a `*_ref` secret-store reference; sync request rejects unknown fields; audit/telemetry redact sensitive keys and bearer strings; provider credentials read from environment only and never included in errors; `.env` excluded; snapshot metadata redacted/rejected; Flowable credentials not logged. | `tests/test_contracts.py`, `test_git_sync.py`, `test_audit.py`, `test_flowable.py`; secret-scanning CI and response/log review. | Operator misconfiguration outside the repo; mitigated by `.env` hygiene and secret-store references. |
| **TM-07** Profile/RBAC escalation | Misconfigured group mapping or client hint grants extra permissions or cross-project visibility. | Unauthorized read/write/deploy. | Group claims mapped only through versioned `config/project_profiles.yaml`; unknown groups get no permissions; unknown required profiles fail closed; catalog/workspace visibility filters by required profile permissions and `private` discoverability restricts to bound profiles/admin; JWT claims cannot set roles directly; all mutations require explicit permissions and are audited; project profile registry snapshot persisted with version. | `tests/test_rbac.py`, `test_api_stage2.py`, `test_repository_postgres.py`; audit denial review. | Misconfiguration in reviewed profile YAML; change control and tests on versioned registry. |
| **TM-08** IdP/JWKS failure or algorithm confusion | Attacker uses `none`/HS256 token or unknown key; IdP outage causes fail-open. | Auth bypass or outage. | Allowed algorithms restrict to RS256 by default; unknown `kid` triggers one forced JWKS refresh then 401; invalid issuer/audience/expiry rejected; missing JWKS raises 503 fail-closed; no default dev token bypass. | `tests/test_identity.py`, `test_app.py`; auth-unavailable and auth-denial alerts. | JWKS fetch is unauthenticated HTTPS in local reference; production requires trusted TLS/network egress policy. |
| **TM-09** Malicious manifest/BPMN content | Path traversal, XML entity expansion, DTD, script tasks, arbitrary Java delegates or runaway manifests fetched from Git or uploaded to workflow API. | Remote code execution, data exfiltration, denial of service. | Safe relative POSIX manifest path validation (no traversal/absolute/backslash); max 1 MB manifest size; YAML safe_load/JSON only; JSON Schema + graph/secret validation; BPMN approved-element subset rejects DTD/entities, scripts, classes/delegate/expression attributes, non-external service tasks; BPMN candidate groups required; engine credentials backend-only; no Flowable UI exposed. | `tests/test_git_sync.py`, `test_contracts.py`, `test_flowable.py`, `test_api_stage2.py`. | New BPMN features require explicit validator allow-list review before use. |
| **TM-10** Audit tamper or loss | Attacker updates/deletes audit events or suppresses audit on a mutation. | Loss of non-repudiation. | Append-only PostgreSQL `audit_events` table with trigger rejecting UPDATE/DELETE; memory/JSONL stores expose no update/delete API; every mutation/workflow/git/webhook/denial records versioned event with initiator, executed-as, profiles, rationale, correlation ID, redacted metadata; audit persistence is fail-closed for required actions while telemetry is fail-open. | `tests/test_migrations_postgres.py`, `test_audit.py`; count/trigger checks; audit export alarms. | DB superuser can disable triggers in a compromised database; mitigated by least privilege, backups and future WORM/export retention. |
| **TM-11** Telemetry poisoning / PII leakage | Sensitive values sent to OTLP collector or attacker floods exporter. | Privacy breach or telemetry loss. | Bounded async queue with fail-open drop; attributes limited to identifiers/outcomes/routes, never bearer tokens/secrets; redaction processor on platform collector; audit metadata redacted; telemetry failure cannot block mutation. | `tests/test_telemetry.py`, `test_audit.py`; collector redaction tests. | Collector outage drops telemetry (bounded queue); mitigated by persistent buffer and alerting in platform side. |
| **TM-12** Cross-workspace/tenant catalog leakage | Caller searches catalog and sees assets/workspaces they are not entitled to. | Confidential metadata exposure. | Catalog queries require `catalog.read`; visibility enforced per asset project profile and discoverability (`private` restricted to bound profile/admin); direct access to inaccessible workspace/project/asset returns 404; Git/repository sync import requires `asset.write`; profiles versioned. | `tests/test_api_stage2.py`, `test_rbac.py`. | Name collisions or guessed IDs return 404 rather than confirming existence; API query limits to be hardened with pagination. |
| **TM-13** Secret-manager exposure or provider lock-in | Credentials leaked to clients/logs, or applications coupled directly to OpenBao/provider APIs making rotation/swap risky. | Credential compromise or inability to rotate providers. | Provider-neutral `secret://` references resolved only through `HttpSecretBrokerClient` to the platform keyvault broker; OIDC caller auth and namespace prefix scoping enforced by broker; OpenBao internal-only behind swappable provider adapter; values/tokens excluded from audit/telemetry/errors; local env fallback is explicit development-only; secret references validated against traversal and broker failures fail closed. | `tests/test_secret_broker.py`, `tests/test_spbroker.py`, platform `tests/test_keyvault_broker.py`; audit reveals reference paths only, never values. | Broker availability/HA and production OpenBao hardening (raft/auto-unseal/AppRole/TLS) are platform follow-ups; malicious broker compromise remains high-impact and requires least privilege/rotation. |
| **TM-14** Browser token theft, XSS or client-side authorization bypass | Malicious asset/trust metadata injects script, stolen user token replayed, or UI-only permission checks hide controls while API permits action. | Account takeover or unauthorized actions; false sense of access control. | SPA uses OIDC Authorization Code + PKCE public client, keeps only user tokens (never service-principal secrets) in session/memory, renders metadata through React escaping with no unsafe HTML injection, treats permissions as projection only and calls server-side authorized APIs for every action; Flowable UI/IDM is never exposed; reject/strict CSP and short token TTL production follow-ups. | UI Vitest/Testing Library tests for RBAC-aware rendering, task rationale enforcement, trust status display and no credential storage; API tests cover 401/403 and server enforcement. | Browser compromise/XSS remains high impact; mitigated by short-lived tokens, server authorization and future CSP/trusted frontend hardening. |
| **TM-15** Stale/TOCTOU approval or self-approval | Approver authorizes a request before seeing the plan, a self-approving initiator advances a task, or desired/observed state changes between approval and apply causing unreviewed deployment. | Unauthorized or unreviewed changes deployed. | Plan is generated and persisted before approval; task/instance/approval carry `planHash`, summary and gate; apply re-plans and rejects changed state or mismatched approval with no adapter writes; task completion enforces approver != initiator, rationale and project/workspace/candidate visibility; approvals/history APIs require deployment RBAC; claim/unclaim audited. | `tests/test_deployment_engine.py`, `tests/test_workflows.py`, `tests/test_browser_auth.py`; API/UI approval tests; audit `workflow.task.*`/deployment events. | Flowable/local metadata dual-write reconciliation remains a follow-up; failed apply records failure and requires re-approval. |
| **TM-16** Unauthorized or destructive stream schema/topic changes | A stream deployment changes partitions/retention unexpectedly, registers an incompatible schema, exposes registry/Kafka errors with tokens, or deletes a pre-existing topic/schema during rollback. | Data loss or schema breakage on shared event streams. | Stream config and schema are part of the deterministic plan hash and trust gate; apply requires human approval; Kafka/Apicurio calls use the product service principal and fail closed; partition shrinkage is rejected; schema compatibility rule is enforced; rollback only restores prior observed state or deletes resources created by the apply; errors redact credentials/tokens. | `tests/test_stream_adapter.py`, `tests/test_planner_policy.py`, live Kafka/Apicurio e2e; audit `deployment.step.*` and adapter metrics. | Kafka ACL/SASL authorization and registry RBAC are follow-up hardening; local reference listeners are loopback-only. |

## 4. Fail-open versus fail-closed decisions

| Path | Behaviour | Rationale |
| :--- | :--- | :--- |
| OIDC verification/JWKS, permission checks, project-profile mapping | **Fail closed** (401/403/503) | Authorization and identity are non-negotiable gates. |
| Audit record persistence, contract validation, trust/publish/deploy gates, webhook signature verification, required approvals | **Fail closed** | A mutation without attribution, valid contract, verified trust or approval must not proceed. |
| OTLP logs/metrics/traces export | **Fail open** (bounded queue) | Observability outage must not take down the control plane; platform collector persists buffer. |
| Git provider fetch / Flowable engine outage | **Fail closed** (503, no partial import/auto-approval; deployment marked failed) | Never deploy or approve on unverifiable state. |
| Trust observation absence/staleness | **Explicit `unknown`/`stale` and gates block** | Never coerce missing platform signals to healthy. |
| Keyvault/secret broker unavailable or unauthorized | **Fail closed** (503/403, no secret resolution; no fallback to real credentials) | Secrets and credentials must come only through the authenticated broker boundary. |

## 5. Security review and test expectations

- Every new route defaults to authenticated/authorized; only `/health` and the
  signature-authenticated `/api/v1/git/webhooks/{provider}` are unauthenticated.
- Security regression tests are required for: anonymous 401, wrong-profile 403,
  disallowed JWT algorithm/issuer/audience/expiry/unknown key, secret/token
  redaction, webhook signature/replay, path traversal, BPMN injection,
  optimistic-concurrency conflict and fail-closed engine/database outages.
- Cross-boundary D4 flows carry `data_classification` and `resilience`; changes
  require review (`.github/workflows/d4.yml` boundary audit on pull requests).
- Production hardening follow-ups tracked in the plan: TLS/mTLS, external
  secret manager, IdP per-product clients, audit retention/WORM export, rate
  limiting/pagination, and live Flowable/PostgreSQL integration drills.
