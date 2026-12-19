# Evidence Log: {{Plan / Spec ID}}

**Related:** [Specification](../../docs/specification.md) · [Docs index](../../docs/README.md) · [Template index](README.md) · [Plan](plan-template.md) · [Tasks](tasks-template.md) · [Progress log](progress-log-template.md)

**Subject:** PLAN-{{ID}} / SPEC-{{ID}}
**Maintained by:** {{author}}
**Purpose:** Objective, checkable proof that each acceptance criterion and CI gate is satisfied. A claim without an entry here is not considered done.

## Entry Format

Each entry answers: *what was run, what was observed, where the proof lives.*

---

### EVD-{{SEQ}} — {{Claim being evidenced}}

- **Date:** {{YYYY-MM-DD}}
- **Author:** {{name}}
- **Traceability:** `{{ARCH-ID or REL-ID}}` / task {{TICKET-ID}}
- **Type:** test | lint | schema-validation | benchmark | manual-verification | screenshot | log
- **Command / Procedure:**

  ```bash
  {{exact command or reproduction steps}}
  ```

- **Observed Result:** {{output summary or pass/fail}}
- **Proof Artifact:** {{link to file, log, PR comment, CI run URL}}
- **Notes:** {{caveats, environment versions}}

---

## Acceptance Criteria Coverage

| Criterion (from spec/plan) | Evidence IDs | Covered? |
| :--- | :--- | :--- |
| {{AC-1}} | EVD-01, EVD-02 | [x] |
| {{AC-2}} | — | [ ] |

## CI Gate Evidence (spec §5.8)

| Gate | Run URL / Ref | Date | Result |
| :--- | :--- | :--- | :--- |
| Schema validation | {{url}} | | pass/fail |
| Compiler determinism (byte-compare) | {{url}} | | pass/fail |
| Golden-artifact comparison | {{url}} | | pass/fail |
| Linter — orphan / ghost / diagram / drift | {{url}} | | pass/fail |
| Boundary audit (`--fail-on-boundary`, `--security-label`) | {{url}} | | pass/fail |
