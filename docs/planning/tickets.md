# D4 Work Breakdown

## D4-T-EBE056C0 — [SYS-CONTROL-PLANE.CNT-CANVAS] Implement Control Plane Canvas UI
**Ticket ID:** `D4-T-EBE056C0`
**Type:** Epic
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS`
**Description:** React and TypeScript single-page application for editing workspace topologies, reviewing deployment plans, managing project-profile views and inspecting audit history.
**Standards:** OIDC Authorization Code + PKCE, WCAG 2.2 AA
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-EBE056C0` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-11CE8CA9 — [SYS-CONTROL-PLANE.CNT-DEPLOYER] Implement Deployment Engine
**Ticket ID:** `D4-T-11CE8CA9`
**Type:** Epic
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER`
**Description:** Deterministic planner, apply/rollback executor, product service-principal broker and asset adapter runtime for control-plane deployments.
**Standards:** OAuth 2.0 Client Credentials, OpenTelemetry 1.x, Unity Catalog REST / Iceberg REST
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-11CE8CA9` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-A6CEB237 — [SYS-CONTROL-PLANE.CNT-API.CMP-POLICY] Implement Deployment Policy and Approval Engine
**Ticket ID:** `D4-T-A6CEB237`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-API.CMP-POLICY`
**Description:** Evaluates deployment policy requirements, separation-of-duties and approval rules before a plan can be applied.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-POLICY`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-POLICY` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-A6CEB237` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-E10807D3 — [SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW] Implement Project Profile and Group View
**Ticket ID:** `D4-T-E10807D3`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW`
**Description:** Displays the effective project profile, OIDC security-group mapping and product service principals for a project without exposing credentials.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-E10807D3` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-1E6951B7 — [SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT] Implement Typed Control-Plane API Client
**Ticket ID:** `D4-T-1E6951B7`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT`
**Description:** OpenAPI-typed client with OIDC bearer-token handling that never persists service-principal secrets in the browser.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-1E6951B7` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-6884789D — [SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS] Implement Drag-and-Drop Workspace Canvas
**Ticket ID:** `D4-T-6884789D`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`
**Description:** Edits project and workspace topologies: asset nodes, source and destination links, environment bindings and product service-principal assignments.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-6884789D` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-E9DB699A — [SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW] Implement Product Catalog and Trust Card View
**Ticket ID:** `D4-T-E9DB699A`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW`
**Description:** User-facing searchable product catalog and product trust card: owner, contract/version, classification, freshness and health, quality and gate status, lineage/provenance, Git/deployment provenance, access scope and compatibility/deprecation policy.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-E9DB699A` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-397F8D18 — [SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW] Implement Deployment Preview and Audit View
**Ticket ID:** `D4-T-397F8D18`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW`
**Description:** Shows deterministic plan/apply/rollback previews, deployment history and the audit timeline for a workspace.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-397F8D18` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-E93B29D5 — [SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY] Implement Apply and Rollback Executor
**Ticket ID:** `D4-T-E93B29D5`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY`
**Description:** Executes approved plans idempotently in dependency order, records each adapter action and supports rollback to the prior revision.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-E93B29D5` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-8E26DDE8 — [SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER] Implement Database Adapter (Unity Catalog / Iceberg)
**Ticket ID:** `D4-T-8E26DDE8`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER`
**Description:** First asset adapter: plans and provisions governed schemas, tables and grants through Unity Catalog and Iceberg REST as the product service principal.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-8E26DDE8` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-09796DAC — [SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS] Implement Durable Deployment Job Worker
**Ticket ID:** `D4-T-09796DAC`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS`
**Description:** Claims scoped deployment jobs from the metadata store, enforces leases and retries and records progress with audit correlation IDs.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-09796DAC` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-8FA86472 — [SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER] Implement Deterministic Plan Engine
**Ticket ID:** `D4-T-8FA86472`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER`
**Description:** Diffs desired workspace and deployment-target state against observed platform state and emits a reviewable, ordered plan with policy checks.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-8FA86472` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-A9FCA265 — [SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER] Implement Product Service Principal Broker
**Ticket ID:** `D4-T-A9FCA265`
**Type:** Story
**Status:** planned
**Traceability:** `SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER`
**Description:** Obtains product-aligned service-principal tokens through OAuth 2.0 client credentials and scopes runtime tasks to the product's project profile; supports multiple principals per product.
**Required annotation:** `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER` to the implementation.
- [ ] Add a test referencing the ID.
- [ ] Replace `D4-T-A9FCA265` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-5D8FDF56 — [REL-API-API-02] Implement Request deployment policy evaluation and approval decision
**Ticket ID:** `D4-T-5D8FDF56`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-API-API-02`
**Description:** Request deployment policy evaluation and approval decision from SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI to SYS-CONTROL-PLANE.CNT-API.CMP-POLICY; via In-process; synchronous; classification: confidential: policy decisions and approvals
**Required annotation:** `@arch-rel: REL-API-API-02`
**Required test name:** `Test_REL_API_API_02_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-API-API-02` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_API_API_02_Behaviour`.
- [ ] Replace `D4-T-5D8FDF56` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-01F3FA32 — [REL-API-API-03] Implement Record deployment, approval and rollback events
**Ticket ID:** `D4-T-01F3FA32`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-API-API-03`
**Description:** Record deployment, approval and rollback events from SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI to SYS-CONTROL-PLANE.CNT-API.CMP-AUDIT; via In-process; synchronous; classification: internal: audit events
**Required annotation:** `@arch-rel: REL-API-API-03`
**Required test name:** `Test_REL_API_API_03_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-API-API-03` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_API_API_03_Behaviour`.
- [ ] Replace `D4-T-01F3FA32` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-E5F2EAAD — [REL-API-DATAPLATFORM-02] Implement Observe runtime freshness, quality, health and OpenLineage provenance signals
**Ticket ID:** `D4-T-E5F2EAAD`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-API-DATAPLATFORM-02`
**Description:** Observe runtime freshness, quality, health and OpenLineage provenance signals from SYS-CONTROL-PLANE.CNT-API.CMP-TRUST to EXT-DATA-PLATFORM; via HTTPS / JSON; OpenLineage / OTLP; synchronous; classification: internal: product trust and health signals; resilience: Use last-known status with explicit stale indicator; publish/deploy gates fail closed on unavailable required checks
**Required annotation:** `@arch-rel: REL-API-DATAPLATFORM-02`
**Required test name:** `Test_REL_API_DATAPLATFORM_02_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-API-DATAPLATFORM-02` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_API_DATAPLATFORM_02_Behaviour`.
- [ ] Replace `D4-T-E5F2EAAD` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-BB6EC652 — [REL-APPROVER-CANVAS-01] Implement Review plans, approvals and audit history
**Ticket ID:** `D4-T-BB6EC652`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-APPROVER-CANVAS-01`
**Description:** Review plans, approvals and audit history from PER-APPROVER to SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW; via HTTPS / OIDC session; synchronous; classification: internal
**Required annotation:** `@arch-rel: REL-APPROVER-CANVAS-01`
**Required test name:** `Test_REL_APPROVER_CANVAS_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-APPROVER-CANVAS-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_APPROVER_CANVAS_01_Behaviour`.
- [ ] Replace `D4-T-BB6EC652` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-5A837CDC — [REL-BUILDER-CANVAS-01] Implement Design workspace topologies and request deployments
**Ticket ID:** `D4-T-5A837CDC`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-BUILDER-CANVAS-01`
**Description:** Design workspace topologies and request deployments from PER-BUILDER to SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS; via HTTPS / OIDC session; synchronous; classification: internal
**Required annotation:** `@arch-rel: REL-BUILDER-CANVAS-01`
**Required test name:** `Test_REL_BUILDER_CANVAS_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-BUILDER-CANVAS-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_BUILDER_CANVAS_01_Behaviour`.
- [ ] Replace `D4-T-5A837CDC` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-AA84008A — [REL-CANVAS-API-01] Implement Edit projects, workspaces, assets and source/destination links
**Ticket ID:** `D4-T-AA84008A`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-CANVAS-API-01`
**Description:** Edit projects, workspaces, assets and source/destination links from SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS to SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG; via HTTPS / JSON; synchronous; classification: confidential: asset definitions and project profiles
**Required annotation:** `@arch-rel: REL-CANVAS-API-01`
**Required test name:** `Test_REL_CANVAS_API_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-CANVAS-API-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_CANVAS_API_01_Behaviour`.
- [ ] Replace `D4-T-AA84008A` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-255C5A7F — [REL-CANVAS-API-02] Implement Request plans, apply/rollback and inspect deployment audit history
**Ticket ID:** `D4-T-255C5A7F`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-CANVAS-API-02`
**Description:** Request plans, apply/rollback and inspect deployment audit history from SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW to SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI; via HTTPS / JSON; synchronous; classification: confidential: deployment plans and audit history
**Required annotation:** `@arch-rel: REL-CANVAS-API-02`
**Required test name:** `Test_REL_CANVAS_API_02_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-CANVAS-API-02` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_CANVAS_API_02_Behaviour`.
- [ ] Replace `D4-T-255C5A7F` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-8E76DD77 — [REL-CANVAS-API-03] Implement Read effective project profiles, group mappings and principal bindings
**Ticket ID:** `D4-T-8E76DD77`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-CANVAS-API-03`
**Description:** Read effective project profiles, group mappings and principal bindings from SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW to SYS-CONTROL-PLANE.CNT-API.CMP-RBAC; via HTTPS / JSON; synchronous; classification: confidential: access-control metadata
**Required annotation:** `@arch-rel: REL-CANVAS-API-03`
**Required test name:** `Test_REL_CANVAS_API_03_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-CANVAS-API-03` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_CANVAS_API_03_Behaviour`.
- [ ] Replace `D4-T-8E76DD77` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-98C7C277 — [REL-CANVAS-API-04] Implement Send typed authenticated requests and map API responses
**Ticket ID:** `D4-T-98C7C277`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-CANVAS-API-04`
**Description:** Send typed authenticated requests and map API responses from SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT to SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI; via HTTPS / JSON; synchronous; classification: confidential: asset and deployment metadata
**Required annotation:** `@arch-rel: REL-CANVAS-API-04`
**Required test name:** `Test_REL_CANVAS_API_04_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-CANVAS-API-04` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_CANVAS_API_04_Behaviour`.
- [ ] Replace `D4-T-98C7C277` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-1AE4DA1A — [REL-CANVAS-API-05] Implement Browse products and trust cards with freshness, lineage, compatibility and access scope
**Ticket ID:** `D4-T-1AE4DA1A`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-CANVAS-API-05`
**Description:** Browse products and trust cards with freshness, lineage, compatibility and access scope from SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW to SYS-CONTROL-PLANE.CNT-API.CMP-TRUST; via HTTPS / JSON; synchronous; classification: internal: catalog and product trust metadata
**Required annotation:** `@arch-rel: REL-CANVAS-API-05`
**Required test name:** `Test_REL_CANVAS_API_05_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-CANVAS-API-05` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_CANVAS_API_05_Behaviour`.
- [ ] Replace `D4-T-1AE4DA1A` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-F60EE42B — [REL-CANVAS-IDP-01] Implement Authenticate users with OIDC Authorization Code + PKCE
**Ticket ID:** `D4-T-F60EE42B`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-CANVAS-IDP-01`
**Description:** Authenticate users with OIDC Authorization Code + PKCE from SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS to EXT-IDP; via OIDC / HTTPS; synchronous; classification: confidential: identity tokens; resilience: Fail closed on authentication failure
**Required annotation:** `@arch-rel: REL-CANVAS-IDP-01`
**Required test name:** `Test_REL_CANVAS_IDP_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-CANVAS-IDP-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_CANVAS_IDP_01_Behaviour`.
- [ ] Replace `D4-T-F60EE42B` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-2DDF2272 — [REL-DEPLOYER-DATAPLATFORM-01] Implement Plan and apply database assets through Unity Catalog and Iceberg REST
**Ticket ID:** `D4-T-2DDF2272`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DATAPLATFORM-01`
**Description:** Plan and apply database assets through Unity Catalog and Iceberg REST from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER to EXT-DATA-PLATFORM; via HTTPS / JSON; synchronous; classification: confidential: catalog and deployment metadata; resilience: Idempotent apply; retry with backoff; fail closed on authorization error
**Required annotation:** `@arch-rel: REL-DEPLOYER-DATAPLATFORM-01`
**Required test name:** `Test_REL_DEPLOYER_DATAPLATFORM_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DATAPLATFORM-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DATAPLATFORM_01_Behaviour`.
- [ ] Replace `D4-T-2DDF2272` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-CE0B0A04 — [REL-DEPLOYER-DATAPLATFORM-02] Implement Emit OTLP logs, metrics, traces and audit events
**Ticket ID:** `D4-T-CE0B0A04`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DATAPLATFORM-02`
**Description:** Emit OTLP logs, metrics, traces and audit events from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY to EXT-DATA-PLATFORM; via OTLP/HTTP; asynchronous; classification: internal: telemetry and audit; resilience: Buffered exporter; telemetry failure does not block deployments
**Required annotation:** `@arch-rel: REL-DEPLOYER-DATAPLATFORM-02`
**Required test name:** `Test_REL_DEPLOYER_DATAPLATFORM_02_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DATAPLATFORM-02` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DATAPLATFORM_02_Behaviour`.
- [ ] Replace `D4-T-CE0B0A04` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-820FB101 — [REL-DEPLOYER-DB-01] Implement Claim deployment jobs and persist progress
**Ticket ID:** `D4-T-820FB101`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DB-01`
**Description:** Claim deployment jobs and persist progress from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS to SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA; via PostgreSQL wire protocol / TLS; synchronous; classification: confidential: deployment jobs and audit state
**Required annotation:** `@arch-rel: REL-DEPLOYER-DB-01`
**Required test name:** `Test_REL_DEPLOYER_DB_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DB-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DB_01_Behaviour`.
- [ ] Replace `D4-T-820FB101` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-9740A992 — [REL-DEPLOYER-DB-02] Implement Read desired and observed state and write deterministic plans
**Ticket ID:** `D4-T-9740A992`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DB-02`
**Description:** Read desired and observed state and write deterministic plans from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER to SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA; via PostgreSQL wire protocol / TLS; synchronous; classification: confidential: deployment plans and observed state
**Required annotation:** `@arch-rel: REL-DEPLOYER-DB-02`
**Required test name:** `Test_REL_DEPLOYER_DB_02_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DB-02` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DB_02_Behaviour`.
- [ ] Replace `D4-T-9740A992` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-122F4B8F — [REL-DEPLOYER-DEPLOYER-01] Implement Dispatch queued deployment job to deterministic planner
**Ticket ID:** `D4-T-122F4B8F`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DEPLOYER-01`
**Description:** Dispatch queued deployment job to deterministic planner from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS to SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER; via In-process; synchronous; classification: internal: job inputs
**Required annotation:** `@arch-rel: REL-DEPLOYER-DEPLOYER-01`
**Required test name:** `Test_REL_DEPLOYER_DEPLOYER_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DEPLOYER-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DEPLOYER_01_Behaviour`.
- [ ] Replace `D4-T-122F4B8F` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-56B56084 — [REL-DEPLOYER-DEPLOYER-02] Implement Consume approved deterministic plan and record rollback checkpoint
**Ticket ID:** `D4-T-56B56084`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DEPLOYER-02`
**Description:** Consume approved deterministic plan and record rollback checkpoint from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY to SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER; via In-process; synchronous; classification: internal: deployment plan
**Required annotation:** `@arch-rel: REL-DEPLOYER-DEPLOYER-02`
**Required test name:** `Test_REL_DEPLOYER_DEPLOYER_02_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DEPLOYER-02` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DEPLOYER_02_Behaviour`.
- [ ] Replace `D4-T-56B56084` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-FE99A622 — [REL-DEPLOYER-DEPLOYER-03] Implement Invoke database adapter for approved database asset operations
**Ticket ID:** `D4-T-FE99A622`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-DEPLOYER-03`
**Description:** Invoke database adapter for approved database asset operations from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY to SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER; via In-process; synchronous; classification: internal: adapter commands
**Required annotation:** `@arch-rel: REL-DEPLOYER-DEPLOYER-03`
**Required test name:** `Test_REL_DEPLOYER_DEPLOYER_03_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-DEPLOYER-03` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_DEPLOYER_03_Behaviour`.
- [ ] Replace `D4-T-FE99A622` with the tracker ticket ID in `plan_refs` when filed.

## D4-T-C959AB77 — [REL-DEPLOYER-IDP-01] Implement Obtain product service-principal tokens and validate scopes
**Ticket ID:** `D4-T-C959AB77`
**Type:** Integration Task
**Status:** planned
**Traceability:** `REL-DEPLOYER-IDP-01`
**Description:** Obtain product service-principal tokens and validate scopes from SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER to EXT-IDP; via OAuth 2.0 client credentials / HTTPS; synchronous; classification: confidential: service-principal credentials; resilience: Fail closed; rotate tokens; never log credentials
**Required annotation:** `@arch-rel: REL-DEPLOYER-IDP-01`
**Required test name:** `Test_REL_DEPLOYER_IDP_01_Behaviour`
**Acceptance criteria:**
- [ ] Implement the behaviour described above.
- [ ] Add `@arch-rel: REL-DEPLOYER-IDP-01` to the implementation.
- [ ] Add a contract/integration test named `Test_REL_DEPLOYER_IDP_01_Behaviour`.
- [ ] Replace `D4-T-C959AB77` with the tracker ticket ID in `plan_refs` when filed.

