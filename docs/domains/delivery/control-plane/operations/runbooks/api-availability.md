# Runbook — API availability and latency

## Symptoms

- Alert `api-availability-fast-burn`, `api-readiness-failed` or `api-latency-p95`.
- `GET /health` non-200 or `GET /ready` returns 503.

## Triage

1. Check `GET /health` then `GET /ready`; inspect `dependencies` for
   `database`, `workflow_engine` and `identity_provider`.
2. If database unhealthy, follow [PostgreSQL runbook](postgresql-backup-restore.md).
3. If workflow engine unhealthy, follow [Flowable runbook](flowable-workflow.md).
4. If identity provider unhealthy, follow [Identity provider runbook](identity-provider.md).
5. Inspect recent deployment/audit events via `GET /api/v1/audit/events` with an
   `audit.read` principal; correlate by `X-Correlation-ID` and check OTLP
   metrics/logs for the failing route.
6. For latency without errors, check adapter timeouts, Flowable latency and
   database connection saturation; no secrets or raw tokens in logs.

## Recovery verification

- `/ready` returns 200 with all critical dependencies `healthy`.
- Error-budget burn alert clears or is acknowledged with correlation evidence.
- Record any manual intervention in audit/incident notes without secret values.
