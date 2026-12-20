# Diagram-Driven Spec: {{Title}}

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Sidecar starter](sidecar-starter-template.yaml) · [Tasks](tasks-template.md) · [Evidence](evidence-template.md)

**Spec ID:** SPEC-DIAG-{{ID}}
**Status:** draft | in-review | approved
**Author:** {{author}}
**Date:** {{YYYY-MM-DD}}
**Sidecar:** `system.arch.yaml` (repo root, `schema_version: "1.0"`)

> This spec is **driven from the sidecar**. The sidecar is the single source of
> truth for topology (per `../specification.md` v1.0.0); diagrams and the
> work breakdown below are compiled views. Edit the sidecar, then regenerate —
> generated artifacts MUST NOT be hand-edited.

## 1. Sidecar Delta

List the exact nodes added/changed in this spec. IDs follow the D4 taxonomy
(§2.2–§2.3): `SYS-*`, `SYS-*.CNT-*`, `SYS-*.CNT-*.CMP-*`, `EXT-*`, `PER-*`,
`REL-<SRC>-<TGT>-<NN>`.

Endpoint abbreviations (§2.3.2): container name for `CNT-*`; **containing
container name** for `CMP-*`; external name for `EXT-*`; person name for
`PER-*`. `SYS-*` MUST NOT be an endpoint; no self-edges; endpoints resolve in
the same sidecar.

```yaml
# Example: copy the relevant entries from system.arch.yaml here
containers:
  - id: SYS-{{NAME}}.CNT-{{NAME}}
    name: "{{Human-readable name}}"
    type: "service"          # service | gateway | ui | database | queue | cache
    tech_stack: ["{{lang}}", "{{framework}}"]
    owner: "{{team}}"
    status: planned          # planned | active (default) | deprecated

relationships:
  - id: REL-{{SRC}}-{{TGT}}-01
    source: SYS-{{NAME}}.CNT-{{SRC}}.CMP-{{CMP}}   # abbreviation: {{SRC}} = containing container
    target: EXT-{{TGT}}
    label: "{{Action}}"              # label, not name
    protocol: "{{HTTPS / JSON}}"
    sync: true
    data_classification: "restricted: {{PII, Financial}}"
    resilience: "{{Circuit Breaker + Exponential Backoff}}"
```

## 2. Compiled Diagrams

| Zoom Level | View | Artifact | Regenerated |
| :--- | :--- | :--- | :--- |
| L1 | System Context (no `CNT-*`/`CMP-*` IDs) | `docs/architecture-L1.{{mmd|drawio|puml|dsl|md}}` | [ ] |
| L2 | Container View (no `CMP-*` IDs) | `docs/architecture-L2.{{mmd|drawio|puml|dsl|md}}` | [ ] |
| L3 | Component View — `focus: {{CNT-ID}}` (required for L3) | `docs/architecture-L3-{{cnt}}.{{mmd|drawio|puml|dsl|md}}` | [ ] |
| Index | Architecture landing page | `docs/domains/delivery/control-plane/architecture/README.md` | [ ] |

Every artifact begins with the v1.0 provenance header (§4.6):

```text
d4-generated: model-sha256=<64-hex> sidecar-sha256=<64-hex> schema_version=1.0 level=<1|2|3> focus=<CNT-ID|-> target=<mermaid|drawio|plantuml|structurizr|markdown> generator=d4-compiler/<semver>
```

`model-sha256` (the hash of the filtered model for this target/level/focus) is
the drift authority.

## 3. Boundary & Security Audit

A cross-boundary flow is a relationship with **exactly one `EXT-*` endpoint and
one `CNT-*`/`CMP-*` endpoint** (§4.3). Person-to-container edges are not
boundary crossings.

| Rel ID | Cross-boundary? | Data Classification | Security Review |
| :--- | :--- | :--- | :--- |
| `REL-...` | yes/no | public / internal / confidential / restricted | required? owner, status |

## 4. Generated Work Breakdown (§5.2)

Tickets come from the compiler's `tickets` mode. Titles:

- Epic: `[<CNT-ID>] Implement <container name>`
- Story: `[<CMP-ID>] Implement <component name>`
- Integration Task: `[<REL-ID>] Implement <relationship label>`

| Ticket | Title | Entity | Status |
| :--- | :--- | :--- | :--- |
| {{TICKET-ID}} | `[CMP-*] Implement {{name}}` | `CMP-*` (`planned`/`active`, empty `plan_refs`) | todo |
| {{TICKET-ID}} | `[REL-*] Implement {{label}}` | `REL-*` | todo |

Rules: `planned` and `active` entities with empty `plan_refs` get tickets;
`deprecated` entities are skipped; ticket IDs are written back into the
sidecar's `plan_refs` arrays. An `active` entity with empty `plan_refs` also
produces a linter advisory (retrofit).

## 5. Implementation Annotations Contract (§5.3)

```go
// @arch-id: SYS-{{NAME}}.CNT-{{NAME}}.CMP-{{NAME}}
// @arch-rel: REL-{{SRC}}-{{TGT}}-01
```

```hcl
tags = {
  ArchID   = "SYS-{{NAME}}.CNT-{{NAME}}"   # arch_id also recognized (--iac)
}
```

Test naming (hyphens → underscores): `Test_REL_{{SRC}}_{{TGT}}_01_{{Behaviour}}`
(`--tests`). `@arch-id`/`@arch-rel` annotations are required for every `active`
container, component, and relationship; `planned` and `deprecated` are exempt.
Annotating `EXT-*`/`PER-*` IDs is not a ghost.

## 6. CI Gate Checklist (§5.8)

Before approval, the gate must be green:

- [ ] **Schema validation** — sidecar validates against `schema/d4-arch.schema.json`
- [ ] **Compiler determinism** — compile twice, byte-identical
- [ ] **Orphan / Ghost checks** — every `active` node/rel annotated; no unknown IDs in code
- [ ] **Diagram validation** — expected node/REL IDs present per view, no unexpected IDs
- [ ] **Drift Check** — linter recomputes `model-sha256` per render target; no stale or malformed artifacts
- [ ] **Boundary Audit** — changed `EXT-*` crossings fail (`--fail-on-boundary`) unless the PR carries the security label (`--security-label`)

## 7. Approvals

| Role | Name | Date | Result |
| :--- | :--- | :--- | :--- |
| Architecture | | | |
| Security (if §3 has crossings) | | | |
| Owning team | | | |
