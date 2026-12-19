# Sidecar Review Checklist

Pre-merge checklist for PRs that modify a D4 sidecar (`system.arch.yaml` or any
`*.arch.yaml`), per `../specification.md` v1.0.0. The counterpart for
compiled diagrams is `diagram-review-checklist-template.md`.

## Schema (§2.8, §2.10)

- [ ] `schema_version` unchanged, or a documented migration with a migration note beside the schema
- [ ] Sidecar validates against `schema/d4-arch.schema.json`
- [ ] No unknown fields (`additionalProperties: false`); every required field present
- [ ] `type` declared on every container, component, external, and person, using only the §2.5 enum values

## IDs (§2.3)

- [ ] Node IDs match the Appendix A regexes; names are uppercase ASCII with no leading/trailing or double hyphens
- [ ] Relationship IDs: `REL-<SRC>-<TGT>-<NN>` with §2.3.2 abbreviation rules; `<NN>` zero-padded `01`–`99` scoped to the ordered pair
- [ ] No `SYS-*` relationship endpoint; `source` ≠ `target`; both endpoints resolve in the same sidecar
- [ ] No duplicate node or relationship IDs across every sidecar in the lint run
- [ ] No ID reused after deletion or deprecation

## Lifecycle (§2.4)

- [ ] `status` present only on containers, components, and relationships — never on `SYS`, `EXT`, or `PER`
- [ ] `planned` used only for designed-but-unimplemented entities (Orphan Check exempt)
- [ ] `deprecated` entities kept with IDs reserved, still rendered; removal is a separate, reviewed change

## Relationships (§2.6)

- [ ] `label` used (not `name`); `sync` explicit or intentionally defaulted to `true`
- [ ] `data_classification` from the recommended vocabulary where sensitive
- [ ] Every relationship with exactly one `EXT-*` endpoint (cross-boundary, §5.7) has a security-review entry in the PR description
- [ ] `plan_refs` updated with the tickets generated from new/changed entities (§5.2)

## Render Targets (§2.7)

- [ ] `format` ∈ {mermaid, drawio, plantuml, structurizr, markdown, architecture-index}
- [ ] `output` paths relative to the sidecar's directory and unique within the sidecar
- [ ] `zoom_level` present on every target; `focus` present on and only on `zoom_level: 3` targets, naming a `CNT-*` in this sidecar
- [ ] All declared outputs regenerated in this PR (Drift Check recomputes `model-sha256`)

## Sidecar Hygiene (§6)

- [ ] No secrets, credentials, or customer data — classifications and references only
- [ ] Comments/whitespace changes only where intended (they do not affect hashes, semantic changes do)
