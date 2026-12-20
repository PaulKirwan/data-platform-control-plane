# Control-Plane Runbooks and On-Call Map

**Owner:** `data-platform-team` · **Primary on-call:** `platform-oncall` ·
**Escalation:** `platform-leads` · **Alert route:** `platform-alerts`

Machine-readable SLOs and alert rules are in
`config/operations/operations.yaml`. Use `GET /ready` for dependency triage and
`GET /api/v1/operations/status` (requires `operations.read`) for SLO/alert
definitions, worker heartbeats and recent operational actions.

## Severity and response

| Severity | Examples | First response | Escalation |
| :--- | :--- | :--- | :--- |
| Critical | `/ready` failing, Flowable outage blocking approvals, audit write failure, stale deployer heartbeat, failed backup/restore verification | Acknowledge alert; run dependency runbook; preserve audit/correlation IDs; use break-glass runbook only for audited incident actions | Page `platform-leads` within 15 minutes if not restored |
| Warning | API p95 latency, adapter/deployment failure rate elevated, backup age near threshold | Inspect dashboard/traces; check adapter/platform status; schedule fix | Escalate to Critical if customer impact or error budget burn continues |
| Info | Planned rotation, drill completion, capacity review | Track to closure in operational records | None |

## Runbooks

- [API availability and latency](api-availability.md)
- [Deployer worker](deployer-worker.md)
- [PostgreSQL backup and restore](postgresql-backup-restore.md)
- [Flowable workflow engine](flowable-workflow.md)
- [Identity provider and JWKS](identity-provider.md)
- [Deployment adapters](deployment-adapters.md)
- [Secret and key rotation](secret-key-rotation.md)
- [Break-glass procedure](break-glass.md)
- [Release checklist](../release-checklist.md)

## Incident rules

- Never paste tokens, passwords, connection strings or customer data into
  tickets, chat, audit rationale or command output.
- Preserve `X-Correlation-ID`, deployment IDs, workflow instance/task IDs and
  audit event IDs for post-incident review.
- Break-glass records do not grant permissions; they document time-bounded
  emergency actions while normal OIDC/RBAC/approval controls remain enforced.
