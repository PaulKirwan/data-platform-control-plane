# D4 Documentation Templates

Boilerplate templates for the Decomposable Diagram-Driven Documentation (D4)
workflow defined in the [D4 specification](../../docs/specification.md). Copy a
template, replace `{{placeholders}}`, and keep the structure.

**Related:** [Documentation index](../../docs/README.md) · [Specification](../../docs/specification.md) · [Compiler contract](../../docs/compiler.md) · [Linter contract](../../docs/linter.md) · [Decision log](../../docs/internal/decisions.md)

## Template Index

| Template | File | Use When |
| :--- | :--- | :--- |
| Sidecar Starter | [`sidecar-starter-template.yaml`](sidecar-starter-template.yaml) | Standing up a new system's `system.arch.yaml` |
| Spec | [`spec-template.md`](spec-template.md) | Specifying any change or capability |
| Diagram-Driven Spec | [`diagram-driven-spec-template.md`](diagram-driven-spec-template.md) | The change alters the `.arch.yaml` sidecar (topology, containers, relationships) |
| Plan | [`plan-template.md`](plan-template.md) | Turning an approved spec into an execution plan |
| Tasks | [`tasks-template.md`](tasks-template.md) | Breaking a plan into verifiable units of work |
| Evidence | [`evidence-template.md`](evidence-template.md) | Recording objective proof that criteria are met |
| Engineering Work Package | [`ewp-template.yaml`](ewp-template.yaml) | Defining a bounded, traceable unit of engineering work |
| Contract References | [`contracts-template.yaml`](contracts-template.yaml) | Declaring external interface, event, data, or schema contracts |
| Evidence Record | [`evidence-record-template.yaml`](evidence-record-template.yaml) | Recording a reproducible validation result with provenance |
| Exceptions | [`exceptions-template.yaml`](exceptions-template.yaml) | Recording a time-bounded accepted deviation |
| Agent Profile | [`agent-profile-template.yaml`](agent-profile-template.yaml) | Declaring an agent's capabilities, paths, actions, and approvals |
| Execution Request | [`execution-template.yaml`](execution-template.yaml) | Pre-flight binding of an agent, EWP, actions, approvals, and evidence |
| Runtime Snapshot | [`runtime-snapshot-template.yaml`](runtime-snapshot-template.yaml) | Ingesting point-in-time runtime components, dependencies, and contract versions |
| Governance Policy | [`policy-template.yaml`](policy-template.yaml) | Declaring risk tiers, conformance budgets/freshness, and system assignments |
| Decision Log | [`decision-log-template.md`](decision-log-template.md) | Capturing a decision with options and consequences (append-only) |
| Progress Log | [`progress-log-template.md`](progress-log-template.md) | Session-by-session status while executing a plan |
| Pull Request | [`pull-request-template.md`](pull-request-template.md) | PR descriptions that satisfy the D4 CI gates |
| Code Annotations | [`code-annotation-boilerplate.md`](code-annotation-boilerplate.md) | Adding `@arch-id` / `@arch-rel` headers and test names |
| Diagram Review | [`diagram-review-checklist-template.md`](diagram-review-checklist-template.md) | Reviewing compiled diagrams against the Visual Style Contract |
| Sidecar Review | [`sidecar-review-checklist-template.md`](sidecar-review-checklist-template.md) | Reviewing sidecar changes (IDs, lifecycle, render targets, hygiene) |

## Workflow

```
spec ──> plan ──> tasks ──> work sessions (progress log)
  │                                   │
  └── decision log (as needed)        └── evidence log ──> pull request
```

## Conventions

- **Placeholders:** `{{like_this}}` — replace or delete.
- **Traceability IDs:** follow the D4 taxonomy (`SYS-*`, `SYS-*.CNT-*`,
  `SYS-*.CNT-*.CMP-*`, `EXT-*`, `PER-*`, `REL-<SRC>-<TGT>-<NN>`). IDs are unique
  across the lint run. Ticket titles are prefixed with the target ID; ticket IDs
  are recorded back into `plan_refs` in the sidecar.
- **Status vocabularies** are listed at the top of each template; pick one value,
  don't invent new ones.
- **Logs are append-only:** decision logs and progress logs are never rewritten;
  corrections are new entries.
- **Sidecar location:** the linter takes `--arch <path>`; the starter template uses
  `system.arch.yaml` at the repository root. `{{path/to/system.arch.yaml}}`
  placeholders exist for sidecars that live in a subproject.
- **Naming:** `spec-{{id}}.md`, `plan-{{id}}.md`, `tasks-{{id}}.md`,
  `evidence-{{id}}.md`, `decision-log.md` (one per system), `progress-{{id}}.md`.
