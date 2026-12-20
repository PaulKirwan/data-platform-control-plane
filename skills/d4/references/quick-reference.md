# D4 Quick Reference

## IDs

| Kind | Form | Example |
| :--- | :--- | :--- |
| System | `SYS-<NAME>` | `SYS-PAY` |
| Container | `SYS-<NAME>.CNT-<NAME>` | `SYS-PAY.CNT-API` |
| Component | `SYS-<NAME>.CNT-<NAME>.CMP-<NAME>` | `SYS-PAY.CNT-API.CMP-ROUTER` |
| External | `EXT-<NAME>` | `EXT-STRIPE` |
| Person | `PER-<NAME>` | `PER-OPERATOR` |
| Relationship | `REL-<SRC>-<TGT>-<NN>` | `REL-API-STRIPE-01` |

- Component relationship abbreviations use the containing container name.
- `REL` sequence is zero-padded and scoped to the ordered abbreviation pair.
- IDs are globally unique across the lint run and never reused.
- `SYS-*` is not a relationship endpoint; self-edges are not allowed.

## Status

`planned` / `active` (default) / `deprecated` on `CNT`, `CMP`, and `REL` only.

- `planned`: rendered, annotate not required, ticket if `plan_refs` empty.
- `active`: rendered, annotation required, ticket if `plan_refs` empty.
- `deprecated`: rendered muted, no annotation/ticket required.

## Targets

| Target | Format | Artifact |
| :--- | :--- | :--- |
| Mermaid | `mermaid` | `.mmd` |
| Draw.io | `drawio` | uncompressed `.drawio` |
| PlantUML C4 | `plantuml` | `.puml` |

Structurizr is supported in v1.0.

## Zoom levels

- L1: system + connected externals/persons; no `CNT`/`CMP` nodes.
- L2: system boundary + all containers + connected externals/persons; no `CMP`
  nodes.
- L3: focus container + its components + direct sibling containers/externals/
  persons; `focus` required.

## Annotations

```text
@arch-id: SYS-NAME.CNT-NAME.CMP-NAME
@arch-rel: REL-API-STRIPE-01
```

IaC: `ArchID = "SYS-NAME.CNT-NAME"` or `arch_id = "..."`.
Tests: `Test_REL_<SRC>_<TGT>_<NN>_<Behaviour>`.

## Commands

```bash
python3 tools/d4_compile.py render --arch system.arch.yaml --target mermaid --level 2 --out docs/domains/delivery/control-plane/architecture/L2.mmd
python3 tools/d4_compile.py tickets --arch system.arch.yaml --out docs/planning/tickets.md
python3 d4_linter.py --arch system.arch.yaml --src src --tests tests --iac iac
```

These commands run from a scaffolded project; the tools and schema are vendored.

## Never

- Hand-edit generated diagrams or tickets.
- Invent IDs, fields, statuses, or targets.
- Put secrets in a sidecar.
