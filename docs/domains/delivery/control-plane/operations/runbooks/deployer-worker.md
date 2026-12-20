# Runbook — Deployer worker

## Symptoms

- Alerts `deployer-heartbeat-stale` or `deployment-failures-elevated`.
- Jobs stuck in `leased`/`running`, or approval external tasks not advancing.

## Triage

1. Inspect operations status `workers` (heartbeat `lastSeenAt`, `stale`) and
   recent deployment actions via `GET /api/v1/operations/status` using an
   `operations.read` principal.
2. Check deployer container logs for `deployer worker error` summaries (never
   print environment or credentials); verify `DATABASE_URL`, OIDC token
   exchange, Flowable external-task API and adapter endpoints are reachable.
3. Verify `config/project_profiles.yaml` worker groups and service-principal
   credentials referenced via environment/secret broker.
4. If jobs exhausted attempts, inspect deployment audit events for the
   fail-closed gate reasons; fix the target/adapter/trust issue before
   re-requesting approval.

## Recovery verification

- Worker heartbeat age is below the stale threshold in operations status.
- A test deployment job completes or a controlled retry succeeds; failed jobs
  remain audited and never auto-approve.
