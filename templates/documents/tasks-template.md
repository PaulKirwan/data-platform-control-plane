# Tasks: PLAN-{{ID}}

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Plan](plan-template.md) · [Progress log](progress-log-template.md) · [Evidence](evidence-template.md)

**Status:** {{open | in-progress | done}}
**Last updated:** {{YYYY-MM-DD}}

> One task per unit of work small enough to finish and verify in a single session.
> Prefix titles with the D4 Traceability ID when the task maps to a sidecar node.

## Task List

### [{{TICKET-ID | CMP-ID}}] {{Task title}}

- **Status:** todo | doing | blocked | done
- **Traceability:** `{{SYS-*.CNT-*.CMP-* or REL-*}}` / ticket {{TICKET-ID}}
- **Depends on:** {{task / ticket}}
- **Acceptance:**
  - [ ] {{objectively checkable criterion}}
  - [ ] Tests/annotation added (`@arch-id: ...` where applicable)
- **Notes:** {{brief context}}

---

### {{Task title (no arch ID)}}

- **Status:** todo
- **Traceability:** none
- **Acceptance:**
  - [ ] {{criterion}}

## Summary

| Metric | Count |
| :--- | :--- |
| Total | {{n}} |
| Done | {{n}} |
| Blocked | {{n}} (reasons logged in progress log) |

## Done Definition

- [ ] All tasks `done` with acceptance criteria checked
- [ ] The D4 linter (`linter.md` contract) passes (schema / orphan / ghost / diagram / drift / boundary)
- [ ] Spec traceability table updated with final code refs
