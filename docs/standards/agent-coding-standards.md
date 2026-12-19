# Agent Engineering and Coding Standards — Data Platform Control Plane

These instructions apply to every human and agent contributing to
`data-platform-control-plane`. They complement `AGENTS.md`, `system.arch.yaml`
and the architecture decisions in `docs/decisions.md`.

## 1. Stack in use

- Python 3.12+ / FastAPI / Pydantic / PyJWT / PyYAML / pytest + httpx
- PostgreSQL 16 with versioned SQL migrations
- OpenAPI 3.1 and JSON Schema 2020-12 contracts
- OIDC/OAuth 2.0 and OTLP/OpenTelemetry
- React + TypeScript + Vite + React Flow (Canvas UI, planned)
- Flowable Open Source 8.0.0 BPMN/DMN on Java 17 / Spring Boot 4 (workflow
  engine, planned)
- Docker Compose and Git-hosted declarative project manifests
- D4 v2.9 architecture/documentation and traceability

- **D4-first is mandatory:** before building, deploying or running verification
  for any behavioral or architecture change, update the D4 sidecar
  (`system.arch.yaml`), hand-written architecture/decision/ops docs, contracts
  and EWP/plan artifacts and recompile generated views/tickets. Never build
  first and retrofit documentation afterward.

## 2. Strict TDD: red → green → refactor

TDD is mandatory for every behavioral change, bug fix, API change, migration,
adapter and UI component.

1. **Red** — write the focused test first and run it. Confirm it fails for the
   intended reason (missing behaviour, assertion failure), not an import or
   environment mistake.
2. **Green** — write the smallest production change that makes the test pass.
   Do not add speculative behaviour or unrelated refactoring in this step.
3. **Refactor** — improve names, structure and duplication while the test stays
   green. Re-run the focused test and then the full relevant suite.
4. **Protect the regression** — every fixed security, authorization, audit,
   capture/redaction or deployment bug gets a regression test.
5. **Never weaken tests to pass** — no deleting assertions, adding blanket
   skips/xfails, loosening contract checks or bypassing auth gates. If a test is
   genuinely environment-dependent, isolate it as an explicit integration test
   with a documented skip condition.
6. **Test levels:**
   - unit tests for pure logic, profile/RBAC decisions, redaction, payload
     builders and manifest validation;
   - contract tests for OpenAPI, JSON Schemas and D4 BPMN definitions;
   - API tests via FastAPI `TestClient` for status codes, error envelopes,
     auth/authz and audit/telemetry;
   - integration tests with PostgreSQL/Flowable for repositories, transactions,
     migrations and external tasks;
   - security tests for anonymous 401, wrong-profile 403, disallowed JWT
     algorithm/issuer/audience/expiry, service-principal isolation, secret/token
     redaction and fail-closed behaviour.
7. Tests must be deterministic: inject clocks/IDs/transports, use isolated
   fixtures and never rely on the live platform or real credentials.

## 3. Python and FastAPI standards

- Follow PEP 8/PEP 484 with type hints on public functions and dataclasses for
  value objects. Prefer immutable/frozen configuration where practical.
- Keep modules cohesive and dependency-light; use standard library features
  before adding new packages. Pin runtime/test dependencies in
  `requirements*.txt` and `pyproject.toml`.
- Use explicit exception types with HTTP status/code/detail semantics. Never
  broad-except silently; telemetry exporters are the only intentional
  fail-open boundary and must carry a comment.
- FastAPI routes:
  - default to authenticated/authorized; only `/health` is public;
  - enforce permissions via the server-side `Authorizer`, never client hints;
  - return the consistent `{"error": {"code": ..., "message": ...}}` envelope
    for errors;
  - keep request/response models typed and validated at the boundary;
  - document mutations with correlation IDs, audit records and OpenAPI updates.
- Never log raw bearer tokens, authorization headers, cookies, private keys,
  client secrets, service-principal credentials or sensitive claims. Redact
  nested metadata consistently.
- Use environment variables or a secret store for configuration; local defaults
  must be safe placeholders and must not be valid production credentials.
- Keep imports tidy, avoid unused/dead code, and keep functions small enough to
  test directly. Refactor repeated logic into shared helpers.

## 4. Identity, authorization and security

- Humans use OIDC **user identity**; system tasks use product-aligned **service
  principals** (multiple principals per product allowed). Record `initiator`
  and `executed_as` separately on audit records.
- Authorization is OIDC **security groups → versioned project profiles**,
  enforced server-side. Every permission decision must be auditable; denials
  must not leak sensitive resource existence.
- Validate JWT signature via JWKS, allowed algorithms, issuer, audience and
  expiry. Fail closed on IdP/JWKS/configuration errors; cache keys safely and
  honor kid rotation.
- No service-principal/client secrets in the browser, manifests, docs, git,
  tests, logs or sidecar. Never use a human token for automated tasks.
- Validate all external inputs: asset/project manifests, Git webhook bodies and
  signatures, file paths, query limits and JSON Schema inputs. Reject unknown
  properties on security-sensitive objects.
- Mark cross-boundary flows in D4 with `data_classification` and `resilience`;
  changes to `EXT-*` flows require security review.

## 5. PostgreSQL and persistence

- Schema changes are forward/rollback SQL migrations committed under version
  control; never mutate production schema ad hoc.
- Use timestamps in UTC, explicit constraints/foreign keys/uniques/checks,
  parameterized queries and transactions for multi-statement mutations.
- Audit records are append-only; do not expose update/delete paths. Deployment
  plans, approvals and workflow state are immutable history where specified.
- Add optimistic concurrency/version fields for editable aggregates and test
  concurrent update conflicts.
- Test migrations/repositories against PostgreSQL (not only mocks) in the
  integration layer and include rollback/idempotency cases when applicable.
- Database credentials stay in secret/environment configuration; least-privilege
  roles for API, worker and migration identities where separable.

## 6. Workflow engine (Flowable/BPMN)

- Use Flowable Open Source 8.0.0 as the BPMN process engine for approvals,
  lifecycle and policy workflows. Do not use it as a data-pipeline scheduler;
  Dagster remains the data orchestrator.
- Version BPMN definitions in Git, review changes, deploy via API and record the
  process-definition version on approvals/deployments. Keep to an approved BPMN
  subset and document escalation/delegation/timeout semantics.
- The browser never calls Flowable UI/IDM directly. Human tasks reach the React
  task inbox through the control-plane API; external tasks are fetched/locked/
  completed by the deployer idempotently with correlation IDs.
- Service tasks execute under the product service principal, never a human
  token. Handle engine unavailability fail-closed for required approvals (no
  auto-approval/back-door) and retry idempotently.
- Pin Flowable/JDK/Spring versions and test process start/complete/rollback
  paths with integration tests before upgrading. Flowable DMN may route
  decisions only under governed rules; it does not replace RBAC/policy checks.

## 7. React and TypeScript (Canvas UI)

- Use TypeScript `strict` mode; no `any` unless justified and documented.
  Prefer typed API client/models generated/maintained from OpenAPI.
- Use function components and hooks, small presentational components, explicit
  state/error/loading states, and accessible semantic HTML. Meet WCAG 2.2 AA
  (keyboard navigation for canvas/task actions, focus management, labels).
- Use OIDC Authorization Code + PKCE; never store service-principal secrets or
  credentials in browser storage. Treat client-side permission checks as UX
  only—server authorization is authoritative.
- Avoid unsafe HTML injection; sanitize/escape user-visible metadata. Keep
  runtime configuration injected via non-secret environment values.
- Test with a red-first component/integration test suite; cover keyboard,
  denial, loading/error and stale/unknown trust states.

## 8. API and contracts

- Contract-first: update OpenAPI/JSON Schemas and add/adjust contract tests
  before implementation. Version APIs under `/api/v1`; keep error shapes,
  status codes and resource names consistent.
- Every mutation must be idempotent where retryable and return correlation/
  resource identifiers; list endpoints bound results and validate query
  parameters.
- Product trust declarations must satisfy `CONTRACT-CONTROL-PLANE-PRODUCT-TRUST`
  and asset/project payloads must satisfy their JSON Schemas. Unknown/stale/
  untrusted signals must be explicit, never coerced to healthy/trusted.
- Validate `d4.contracts.yaml` content checks and keep contract references
  accurate when architecture IDs change.

## 9. Observability and audit

- Emit OTLP logs, metrics and traces for every request, authorization denial,
  workflow step, plan/apply/rollback and adapter call with correlation IDs.
- Telemetry is fail-open (bounded queue/buffer; collector outage never blocks
  mutations); audit persistence and required permission/approval gates are
  fail-closed.
- Never put PII, tokens or secrets in telemetry attributes. Use structured
  fields (`d4.arch_id`, route, status, duration, actor subject/kind).
- Metrics names follow dotted lower-case conventions (`http.server.request.duration`,
  planned `deployment.apply.duration`, `workflow.task.completed`, etc.).
- Audit records include event version, timestamp, service/environment, action,
  resource, outcome, initiator, executed_as, project-profile names/versions,
  rationale, correlation ID and redacted metadata.

## 10. Docker, Compose and IaC

- Pin image tags (and digests when available); never use `latest` in committed
  runtime config. Keep services loopback-only by default in the reference host.
- Prefer non-root users, read-only root filesystems, explicit health checks,
  least-privilege capabilities and bind mounts for durable state.
- Keep secrets out of compose files, Dockerfiles, scripts and health checks.
- Annotate IaC with D4 `ArchID`/`arch_id` tags for active containers/components.

## 11. D4, docs and cross-project governance

- `system.arch.yaml` is the source of truth. Never hand-edit generated `.mmd`,
  `.drawio`, `.puml`, `.dsl` or generated Markdown/SVG artifacts.
- When behavior maps to an active sidecar entity: update status, `code_refs`,
  `plan_refs`, `@arch-id`/`@arch-rel` annotations and `Test_REL_*` tests; run
  `compile-all --check`, determinism, tickets freshness, policy, contracts,
  agents, runtime validation and the linter before declaring work done.
- Keep `docs/planning/control-plane-plan.md`, `tasks-control-plane.md`,
  `progress-control-plane.md`, decisions and evidence updated as work lands.
- Coordinate platform-side requirements with the `data-platform` repository
  (`docs/spikes/control-plane-integration.md`, `DEC-DP-029`); do not silently
  change platform identity, OTLP or UC contracts without updating both models.
- No secrets, customer data or production credentials in the sidecar, docs,
  fixtures, commits or logs.

## 12. Agent working agreement

- Read the relevant files and tests before editing; preserve existing user work
  and unrelated changes.
- Use the repository `src/` tree for application code and keep changes scoped to
  the task; keep modules in focused subpackages (`api/`, `core/`, `identity/`,
  `observability/`, `contracts/`, `domain/`, `persistence/`, `workflow/`,
  `git/`) rather than a flat package. Do not create parallel implementations or
  duplicate configuration.
- Follow red → green → refactor for every code change; report exact commands and
  results, including any remaining warnings or follow-ups.
- Ask before destructive operations, production actions, credentials changes or
  changes to public contracts that cannot be safely staged. Never bypass hooks,
  CI gates, policy checks or security reviews.
- Prefer small, focused commits with informative messages that explain what
  changed and how it was verified.
