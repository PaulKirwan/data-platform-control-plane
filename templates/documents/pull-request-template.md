# PR: {{Title}}

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Plan](plan-template.md) · [Tasks](tasks-template.md) · [Evidence](evidence-template.md)

<!-- Also place a copy in .github/PULL_REQUEST_TEMPLATE.md if desired -->

**PR #{{n}}:** {{branch → base branch}}
**Implements:** PLAN-{{ID}} / SPEC-{{ID}}
**Traceability IDs touched:** {{CNT-* / CMP-* / REL-*}}

## 1. What & Why

{{2–4 sentences: what changed and which problem from the spec it solves.}}

## 2. Changes

- `{{path}}` — {{what and why}}
- `system.arch.yaml` — {{nodes added/changed: CNT/CMP/REL IDs, or "none"}}

## 3. Diagram Regeneration (Drift Check, §5.6)

- [ ] Sidecar unchanged — no regeneration needed
- [ ] Diagrams regenerated via `tools/d4_compile.py`; every artifact's provenance header carries the current `model-sha256`

## 4. Traceability & Annotations (§5.3)

- [ ] New `active` containers/components/relationships carry `@arch-id` / `@arch-rel` annotations matching the sidecar
- [ ] IaC uses `ArchID = "<ID>"` (or `arch_id`) where applicable (`--iac`)
- [ ] Tests named per convention `Test_REL_<SRC>_<TGT>_<NN>_<Behaviour>` (`--tests`)
- [ ] `plan_refs` updated in the sidecar with ticket IDs
- [ ] No ID reused after deletion/deprecation; no ghost IDs in code

## 5. Boundary & Security Audit (§5.7)

A cross-boundary flow is a relationship with exactly one `EXT-*` endpoint and one
`CNT-*`/`CMP-*` endpoint; person edges are not boundary crossings.

- [ ] No cross-boundary `REL-*` modified
- [ ] Cross-boundary `REL-*` modified → security review requested: {{owner / approval link}} (PR carries `--security-label security-reviewed` or the run fails)

## 6. Verification (§5.8)

| Check | Evidence | Result |
| :--- | :--- | :--- |
| Schema validation | {{CI run url}} | pass |
| Compiler determinism (compile twice, byte-compare) | {{CI run url}} | pass |
| Orphan / ghost / diagram / drift linter | {{CI run url}} | pass |
| Boundary audit vs PR diff | {{CI run url}} | pass |
| Unit/integration tests | {{CI run url}} | pass |
| Manual verification | EVD-{{SEQ}} | pass |

## 7. Reviewer Checklist

- [ ] Compiled diagrams reviewed against the diagram review checklist (style contract, anatomy, edge labels)
- [ ] Scope matches the linked plan; no drive-by changes (or they are called out in §2)
- [ ] Acceptance criteria from the tasks file are demonstrably met
- [ ] Follow-ups filed: {{tickets or "none"}}

## 8. Merge Notes

{{Migration steps, feature flags, docs to update after merge, or "none".}}
