# Code Annotation Boilerplate

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Sidecar starter](sidecar-starter-template.yaml) · [Diagram-driven spec](diagram-driven-spec-template.md)

Traceability annotations required by the D4 Orphan Check and Relationship
Check. Copy the block matching the file type and replace the IDs with values
from `system.arch.yaml`.

## Go / Rust / Java / C-style file header

```go
// @arch-id: SYS-{{NAME}}.CNT-{{NAME}}.CMP-{{NAME}}
// @arch-rel: REL-{{SRC}}-{{TGT}}-01
package {{package}}
```

Apply `@arch-id` once per file (the component the file implements). Add
`@arch-rel` only in files that initiate or terminate the flow.

## Python

```python
# @arch-id: SYS-{{NAME}}.CNT-{{NAME}}.CMP-{{NAME}}
# @arch-rel: REL-{{SRC}}-{{TGT}}-01
```

## Terraform / Pulumi (Infrastructure as Code)

```hcl
tags = {
  ArchID = "SYS-{{NAME}}.CNT-{{NAME}}"   # arch_id spelling also recognized
}
```

Recognition rules (§5.3): source-comment annotations are canonical; IaC tags and
test names are recognized only when the corresponding roots are configured
(`--iac`, `--tests`).

## Integration / contract test naming

```go
func Test_REL_{{SRC}}_{{TGT}}_01_{{Behavior}}(t *testing.T) { ... }
```

```python
def test_rel_{{SRC}}_{{TGT}}_01_{{behavior}}():
```

Rules:

- One `@arch-id` per file; IDs must exist in the sidecar (ghost IDs fail the linter;
  annotating `EXT-*`/`PER-*` known IDs is not a ghost)
- `@arch-rel` IDs use the full REL grammar (spec Appendix A) — keep the exact casing
- Tests named after a `REL-*` ID double as relationship verification for the linter
  (recognition requires `--tests`)
