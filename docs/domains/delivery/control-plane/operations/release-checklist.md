# Release Readiness Checklist (v1.0.0)

Owner: `data-platform-team` · SLO/alert config:
`config/operations/operations.yaml` · Evidence bundle:
`docs/planning/control-plane.evidence.yaml`

## Pre-release gates

- [ ] D4 doctor/compile freshness/determinism, contracts, agents, policy,
      runtime, EWP, evidence, execution, assurance, conformance and strict
      linter pass with zero errors.
- [ ] Full pytest suite with PostgreSQL 16.9 and UI Vitest/TypeScript/Vite build
      pass; compose config validates.
- [ ] Live drills pass on rebuilt stack reporting API version `1.0.0`:
      baseline database e2e, fail-closed smoke, stream/logging/report/remaining
      adapter drills, Stage 7 target/cross-workspace drill and Stage 8
      operations drill.
- [ ] Stage 8 operations drill covers `/health` + `/ready`, SLO/alert status,
      audited break-glass activate/close, audited secret rotation record,
      backup/restore verification into a scratch database (schema versions,
      metadata counts, audit immutability trigger), Flowable outage fail-closed
      `/ready` 503 and recovery, deployer heartbeat freshness and cleanup.
- [ ] No secrets, tokens, credentials, customer data or backup dumps in git,
      docs, sidecar, audit, telemetry or logs; local `.env` remains ignored.

## Operations readiness

- [ ] On-call/owner map and runbooks reviewed: `docs/domains/delivery/control-plane/operations/runbooks/`.
- [ ] SLOs/alerts cover API, deployer, PostgreSQL, Flowable, OIDC IdP and all
      deployment adapters; alert route `platform-alerts` verified.
- [ ] Backup/restore procedure and rotation procedures exercised; residual
      risks documented (production backup encryption/WORM, K8s/network-policy
      execution, secret-manager automation, in-flight Flowable upgrade plan).

## Evidence and release

- [ ] EWP-CONTROL-PLANE-21/RUN-CONTROL-PLANE-20 completed with EVD entries for
      tests, live operations drill, and D4/contract gates.
- [ ] Evidence hashes refreshed across all records; tickets regenerated.
- [ ] Commit/tag `v1.0.0` pushed to `origin/d4-v2.11-alembic` with annotated
      release notes referencing completed Stages 0–8.
- [ ] Release evidence bundle generated from validated evidence records and
      stored with the release artifacts (not committed if containing local paths).
