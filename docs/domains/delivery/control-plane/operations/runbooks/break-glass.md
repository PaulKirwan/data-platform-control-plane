# Runbook — Break-glass procedure

Break-glass is for time-bounded emergency operational actions when normal
service access is impaired. It never disables OIDC verification, RBAC checks
or deployment approval separation of duties.

## Activation

1. Confirm incident severity and scope; notify `platform-oncall`/`platform-leads`.
2. Use the pre-provisioned IdP break-glass admin account/group (stored outside
   the repository); normal MFA/audit controls apply.
3. Record activation via `POST /api/v1/operations/break-glass` with
   `operations.manage`, providing `scope`, `durationMinutes` (5–240) and a
   rationale referencing the incident ID. The API writes audit event
   `operations.break_glass.activated` and persists a time-bounded record.
4. Perform only the minimum actions needed; preserve correlation IDs and audit
   events; never place secrets in rationale/metadata.

## Closure

1. Confirm service recovery (`/ready` healthy, alerts cleared).
2. Close the activation via `POST /api/v1/operations/break-glass/{id}/close`
   with closure rationale; audit event `operations.break_glass.closed`.
3. Rotate any credentials touched during the incident and record the rotation.
4. Schedule post-incident review covering activation/closure, actions taken and
   corrective runbook/control updates.
