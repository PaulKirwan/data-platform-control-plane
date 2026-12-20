# Runbook — Deployment adapters

## Symptoms

- Alert `adapter-failures-elevated`; deployment failures/rollbacks elevated
  across Unity Catalog/Iceberg, Kafka/Apicurio, Grafana, Metabase, Supabase,
  Dagster or Portainer.

## Triage

1. Identify failing asset kind, deployment ID and correlation ID from audit
   events (`deployment.step.*`, `deployment.gate.blocked`) and adapter metrics.
2. Check dependency health and credentials via secret references; verify target
   health/capabilities/quotas in `GET /api/v1/deployment-targets`.
3. Confirm failures are fail-closed, contain no secret/token values, and
   rollback restored prior state or removed created resources.
4. For partial apply, use plan/rollback with fresh approval; never hand-edit
   platform state to match metadata without recording reconciliation.

## Recovery verification

- Adapter failure ratio returns below threshold; a controlled approved apply or
  rollback succeeds with audited outcome and clean telemetry.
