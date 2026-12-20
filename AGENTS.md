# Project Agent Instructions

This project uses **D4 — Decomposable Diagram-Driven Documentation** (v2.11.0).

## Read first

- [Implementation plan](docs/planning/control-plane-plan.md)
- [Architecture overview](docs/domains/delivery/control-plane/architecture/overview.md)
- [Architecture decisions](docs/decisions.md)
- [Agent engineering and coding standards](docs/domains/delivery/control-plane/standards/agent-coding-standards.md)
- [D4 skill](https://github.com/PaulKirwan/d4-docs/blob/main/skills/d4/SKILL.md)
- [`system.arch.yaml`](system.arch.yaml)

## Order of work (mandatory)

1. **Complete the D4 work before any coding.** For every change, first update
   `system.arch.yaml`, the hand-written architecture/decision/ops docs,
   contracts and EWP/planning artifacts, then recompile views and tickets and
   run the D4 gates (`d4_doctor`, compiler, linter, determinism). Start
   implementation only after the D4 artifacts are consistent and green.
2. **Maintain the planning docs.** Keep
   `docs/planning/control-plane-plan.md`, `tasks-control-plane.md`,
   `progress-control-plane.md`, decisions, the relevant
   EWP/evidence/execution files and generated `tickets.md` current before
   declaring work complete. Never rely on chat or commit messages as the
   tracking record.

## Bounded-context layout

Application packages live under `src/control_plane/` (`core`, `interfaces`,
`identity`, `governance`, `delivery`, `persistence`, `observability`,
`operations`, `secrets`); UI code lives under `src/ui/`. Hand-written domain docs
live under `docs/domains/delivery/control-plane/`, while D4 planning, evidence
and decisions stay at their conventional `docs/` governance paths.

## Mandatory TDD and engineering standards

- **Strict TDD red → green → refactor is mandatory** for every behavioral
  change, bug fix, API change, migration, adapter and UI component: write and
  run the focused failing test first, implement the minimal fix to pass, then
  refactor with tests green. Never weaken, delete or skip tests to pass.
- Use the repository `src/` tree for application code; keep code typed,
  cohesive and dependency-light. Follow the detailed stack rules in
  [`docs/domains/delivery/control-plane/standards/agent-coding-standards.md`](docs/domains/delivery/control-plane/standards/agent-coding-standards.md)
  (Python/FastAPI, PostgreSQL migrations, Flowable/BPMN, React/TypeScript,
  OpenAPI/JSON Schema, OTLP/audit, Docker/IaC and D4 governance).
- Security tests for anonymous 401, wrong-profile 403, disallowed JWT
  algorithm/issuer/audience/expiry, service-principal isolation, redaction and
  fail-closed paths are required alongside positive tests.

## Rules

- The `.arch.yaml` sidecar is the source of truth. Never hand-edit generated
  `.mmd`, `.drawio`, `.puml`, `.dsl`, `.md` or `.svg` artifacts under
  `docs/domains/delivery/control-plane/architecture/`.
- Build from the bottom up: governance, identity, contracts, audit and
  observability are gates for every stage — never bolt them on after a UI
  feature.
- Identity model: human interaction uses OIDC **user identity**; product system
  tasks execute as product-aligned **service principals** (potentially multiple
  per product). Authorization is always server-side via OIDC **security groups
  mapped to versioned project profiles**; never rely on client-side permission
  checks.
- Projects must remain deployable from GitHub or a similar Git provider:
  declarative project manifests, signed webhooks or polling, pinned commit SHA,
  and deployment/audit provenance. No credentials/webhook secrets in manifests,
  browser code, git, docs or the sidecar.
- All mutations and deployments must be auditable (`initiator` vs
  `executed_as`) and emit OTLP logs, metrics and traces without blocking core
  operations on telemetry failures.
- Every asset must satisfy the product trust contract, expose a truthful
  user-facing trust card (missing/stale/failing signals must be visible) and
  enforce publish/deploy trust gates fail-closed.
- Keep IDs, statuses, types, and annotations consistent with the D4
  specification. Planned entities are exempt from code/test annotations until
  implementation begins; active entities require annotations and tests.
- Do not commit secrets, tokens, customer data or provider credentials.

## Commands

```bash
python3 tools/d4_doctor.py --arch system.arch.yaml --config d4.config.yaml
python3 scripts/compile-all.py --arch system.arch.yaml --config d4.config.yaml
python3 tools/d4_compile.py tickets --arch system.arch.yaml --out docs/planning/tickets.md
python3 scripts/check-determinism.py --arch system.arch.yaml
python3 tools/d4.py policy validate --policy d4.policy.yaml
python3 tools/d4.py contracts validate --contracts d4.contracts.yaml --arch system.arch.yaml --check-content
python3 tools/d4.py agents validate --agents d4.agents.yaml --strict
python3 tools/d4.py runtime validate --runtime runtime.yaml --arch system.arch.yaml --contracts d4.contracts.yaml
python3 d4_linter.py --arch system.arch.yaml --config d4.config.yaml --strict-tickets
python3 scripts/compile-all.py --arch system.arch.yaml --config d4.config.yaml --check
python3 -m pytest -q
```

Workflow orchestration: Flowable Open Source 8.0.0 (`CNT-WORKFLOW`) runs
approval/lifecycle BPMN processes. Keep process definitions versioned, expose
them only through the control-plane API/React task inbox, and never use
Flowable for data-pipeline scheduling (Dagster remains the data orchestrator).

The D4 v2.11 tooling reference is in [`tools/`](tools/) and
[`schema/`](schema/); project roots live in `d4.config.yaml`.
