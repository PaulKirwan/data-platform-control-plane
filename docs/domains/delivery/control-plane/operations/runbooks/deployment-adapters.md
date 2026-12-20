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

## Source connection / ingestion run failures

1. `source_connection.validation_failed` / `source_connection.discovery_failed`
   in audit: verify the `secret://` reference exists in the KeyVault broker and
   the network from the control-plane API to the source and broker is allowed.
   Responses and persisted `lastError` are intentionally generic/redacted
   (`source connection authentication unavailable` indicates broker-auth
   failure; `validation unavailable` indicates broker/connectivity failure).
   Verify the API/deployer has `svc-control-plane` client credentials and that
   the broker allowlist accepts its OIDC token. `status=failed` persists until
   the next successful validation.
2. `ingestion.run_failed` in audit: verify `DAGSTER_GRAPHQL_URL` is reachable
   from the API container, the pipeline asset's configured job is registered in
   Dagster, and the API service account is allowed to launch runs. The trigger
   response returns no secrets; check the persisted run record (`failed`) and
   correlation ID.
3. `ingestion.run_triggered` records the Dagster run id. Final run status
   polling/refresh remains a console/Dagster follow-up; use the recorded run id
   and correlation ID to correlate with Dagster and OTLP telemetry.
