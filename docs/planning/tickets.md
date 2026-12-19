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

