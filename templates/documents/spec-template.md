# Spec: {{Title}}

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Diagram-driven spec](diagram-driven-spec-template.md) · [Plan](plan-template.md) · [Tasks](tasks-template.md) · [Evidence](evidence-template.md)

**Spec ID:** SPEC-{{ID}}
**Status:** draft | in-review | approved | superseded
**Author:** {{author}}
**Date:** {{YYYY-MM-DD}}
**Traceability:** `SYS-{{NAME}}` (sidecar: `system.arch.yaml`)

## 1. Summary

One-paragraph description of what is being specified and why it exists.

## 2. Problem Statement

- Current state:
- Pain points / drift being eliminated:
- Evidence of the problem: (link to `evidence-{{id}}.md` entries)

## 3. Goals & Non-Goals

### Goals

1. {{Goal 1}}
2. {{Goal 2}}

### Non-Goals

1. Explicitly out of scope: {{X}}
2. Deferred to: {{SPEC-ID / ticket}}

## 4. Requirements

| Req ID | Requirement | Priority | Verification |
| :--- | :--- | :--- | :--- |
| REQ-{{SPEC-ID}}-01 | {{Must/Should/Nice}} | P0 | test / lint / manual |
| REQ-{{SPEC-ID}}-02 | | P1 | |

## 5. Design

### 5.1 Architecture Impact

- New/changed nodes in `system.arch.yaml`: (`CMP-*`, `CNT-*`, `REL-*` IDs)
- Diagrams to regenerate: `docs/architecture-L{{n}}.{{mmd|drawio|puml}}`
- Boundary crossings (`EXT-*`): {{yes/no — security review required if yes}}

### 5.2 Proposed Approach

{{Main design narrative. Include diagrams compiled from the sidecar where relevant.}}

### 5.3 Alternatives Considered

| Alternative | Pros | Cons | Decision |
| :--- | :--- | :--- | :--- |
| A | | | rejected/accepted |
| B | | | rejected/accepted |

## 6. Traceability

| Node / Rel ID | Ticket | Code Ref | Test |
| :--- | :--- | :--- | :--- |
| `CMP-...` | {{TICKET-ID}} | `src/...` | `Test_...` |

## 7. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- |
| {{risk}} | L/M/H | L/M/H | {{mitigation}} |

## 8. Acceptance Criteria

- [ ] {{Criterion 1 — must be objectively checkable}}
- [ ] All `system.arch.yaml` changes compiled and linter green (schema / orphan / ghost / diagram / drift / boundary)
- [ ] Traceability table complete for every `active` node/relationship (planned and deprecated are exempt)

## 9. Open Questions

| # | Question | Owner | Resolved (date) |
| :--- | :--- | :--- | :--- |
| 1 | {{question}} | {{owner}} | |

## 10. Changelog

| Date | Author | Change |
| :--- | :--- | :--- |
| {{YYYY-MM-DD}} | {{author}} | Initial draft |
