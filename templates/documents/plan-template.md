# Plan: {{Title}}

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Tasks](tasks-template.md) · [Progress log](progress-log-template.md) · [Evidence](evidence-template.md)

**Plan ID:** PLAN-{{ID}}
**Status:** draft | in-progress | done | blocked
**Author:** {{author}}
**Date:** {{YYYY-MM-DD}}
**Spec:** SPEC-{{ID}} (`{{path/to/spec.md}}`)
**Traceability:** `SYS-{{NAME}}` / `CMP-*` IDs affected

## 1. Objective

One sentence: what will be true when this plan is done.

## 2. Scope

### In Scope

- {{Deliverable 1}}
- {{Deliverable 2}}

### Out of Scope

- {{Explicitly excluded}}

## 3. Prerequisites & Dependencies

| Dependency | Type | Status | Blocker? |
| :--- | :--- | :--- | :--- |
| {{ticket / SPEC / sidecar change}} | spec / ticket / team | open / done | yes/no |

## 4. Phases

### Phase 1 — {{Name}} (High)

**Problem:** {{Why this phase exists}}

**Changes:**

- File/tooling touched: `{{path}}` — {{what changes}}
- Sidecar impact: {{none | CMP/CNT/REL IDs added or changed}}
- Verification: {{how we know the phase is done}}

### Phase 2 — {{Name}}

<!-- repeat per phase -->

## 5. Work Breakdown → Tasks

Executed via the tasks template: `tasks-{{id}}.md`.

## 6. Rollout & Verification

- [ ] CI linter green (schema / orphan / ghost / diagram / drift / boundary)
- [ ] {{Integration test / canary / migration step}}
- [ ] Docs + diagrams regenerated and committed

## 7. Risks

| Risk | Mitigation |
| :--- | :--- |
| {{risk}} | {{mitigation}} |

## 8. Progress Log

Maintained in `progress-{{id}}.md` — update at the end of every work session.
