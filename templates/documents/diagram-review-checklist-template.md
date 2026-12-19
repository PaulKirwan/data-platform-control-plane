# Diagram Review Checklist

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Diagram-driven spec](diagram-driven-spec-template.md) · [Code annotations](code-annotation-boilerplate.md)

Pre-merge checklist for reviewing **compiled** D4 diagrams (`.mmd`, `.drawio`,
`.puml`, `.dsl`, `.md`), per `../specification.md` v1.0.0 §3–§4. Diagrams are build
products — reviewers verify fidelity and style-contract compliance, never
hand-edit the artifact.

## Source of Truth

- [ ] Sidecar unchanged since last compile, or diagrams regenerated in this PR
- [ ] Provenance header present, well-formed, and current:
      `d4-generated: model-sha256=... sidecar-sha256=... schema_version=1.0 level=... focus=... target=... generator=...`
- [ ] `model-sha256` matches the linter's recomputation (drift authority)
- [ ] No manual edits to generated artifacts (diff shows only compiler output)

## Node Anatomy (Content Contract, §4.2)

Every container, component, external, and person shows, in vertical order:

- [ ] ID badge: `[TRACEABILITY-ID]` in monospace
- [ ] Title in bold, with ` (planned)` or ` (deprecated)` appended per status
- [ ] Stereotype: `*[Kind: type; tech_stack]*` — `; tech_stack` omitted when empty
- [ ] Standards line: `🏷️ Standards: tag1, tag2` — the whole line omitted when no standards declared
- [ ] Boundary labels are `[SYS-ID] Name` only; person labels use `[PER-ID] Name [Person: type]`

## Styling (Visual Contract, §4.1)

- [ ] System boundary: dashed `4 4`, fill always `#F8FAFC`, stroke `#94A3B8`, text `#1E293B`
- [ ] Container: `#EFF6FF` fill / `#60A5FA` stroke, rounded rectangle
- [ ] Datastore: `#EEF2FF` / `#818CF8`, cylinder · Queue: `#FFF1F2` / `#FB7185` · Cache: `#F0FDFA` / `#2DD4BF`
- [ ] Component: `#F8FAFC` fill / `#38BDF8` stroke, rounded rectangle
- [ ] External system: `#E2E8F0` / `#94A3B8` (muted)
- [ ] Person: external `#FFFBEB` / `#FBBF24`; internal `#EFF6FF` / `#60A5FA` — both person/actor shape
- [ ] Deprecated modifier: dashed `4 2`, `#F8FAFC` / `#CBD5E1` / `#64748B`, inherits shape
- [ ] Zoom level correct (§3): L1 = black-box `SYS-*` + connected `EXT-*`/`PER-*`, no `CNT-*`/`CMP-*` IDs; L2 = all `CNT-*`, no `CMP-*` IDs; L3 = `focus` container's components + collapsed sibling containers, no sibling components

## Edges & Relationships (§3.1, §4.3)

- [ ] Single-relationship label: `[REL-ID] Action (Protocol)`
- [ ] Aggregated edge label: every constituent ID inside brackets, comma-separated — `[REL-A-01, REL-B-01] Merged action (Merged protocols)`
- [ ] Synchronous flows: solid line, filled arrowhead
- [ ] Async flows (`sync: false`): dashed line, open arrowhead where supported
- [ ] Cross-boundary (exactly one `EXT-*` endpoint, one `CNT-*`/`CMP-*` endpoint): `#DC2626`, width `2`, `🔒` in label
- [ ] Person-to-container edges are NOT styled as boundary crossings

## Status Styling (§4.4)

- [ ] `planned`: normal palette + ` (planned)` suffix — NOT muted
- [ ] `active`: normal palette, no suffix
- [ ] `deprecated`: deprecated modifier, dashed outline, ` (deprecated)` suffix — still rendered in every view where its endpoints are rendered
- [ ] Aggregated edge status per §3.1 (deprecated only if every constituent is)

## Determinism (§4.5)

- [ ] Nodes sorted by ID, edges sorted by (source, target, sync, REL IDs)
- [ ] No timestamps, hostnames, absolute paths, or random IDs in the artifact

## Traceability

- [ ] Every node/`REL-*` ID in the diagram is expected for that view (two-directional check, §5.5)
- [ ] New/changed cross-boundary `REL-*` IDs appear in the PR's boundary audit (security review if `--fail-on-boundary` is set)
