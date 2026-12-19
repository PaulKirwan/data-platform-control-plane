# D4 Sidecar Schema Changelog

The sidecar schema is versioned independently of the specification via
`schema_version` in each sidecar (`MAJOR.MINOR`, spec §2.10).

## Policy

- **`1.0` is frozen for the v1.0 release.** Any incompatible model change
  (removing/renaming fields, changing enum values or ID grammar) bumps the
  schema MAJOR and MUST ship a migration note in this directory
  (`schema/migrations/<version>.md`).
- A **major mismatch** MUST fail validation in the compiler and linter
  (`schema_version` `2.x` vs `1.x`).
- A **minor mismatch** SHOULD produce a warning and continue.

## Versions

| Version | Status | Notes |
| :--- | :--- | :--- |
| 1.0 | frozen (v1.0.0, 2026-12-05); used by v2.11.0; `{docs}/` output support is additive | Initial schema: SYS/CNT/CMP/EXT/PER/REL entities, lifecycle status on CNT/CMP/REL only, `type` enums per §2.5, conditional `focus` rules for `zoom_level`, render-target formats `mermaid`/`drawio`/`plantuml`/`structurizr`/`markdown`/`architecture-index`. v1.1 allows an optional `{docs}/` prefix in `render_targets.output`; existing paths are unchanged and no schema_version bump is required. |

## Separate governance schemas

- `d4-policy.schema.json` (v2.0.0) versions organizational risk policy via
  `policy_version` (`1.0`). It is intentionally separate from the frozen
  `.arch.yaml` sidecar schema.
- `d4-runtime.schema.json` (v1.7.0) versions ingested runtime snapshots via
  `runtime_version` (`1.0`).
