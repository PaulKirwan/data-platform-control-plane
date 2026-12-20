# Runbook — PostgreSQL backup, restore and verification

## Backup

1. Take a custom-format dump of the control-plane database (includes
   control-plane migrations/metadata/audit and Flowable schema) with `pg_dump
   -Fc`; store it in access-controlled, encrypted storage. Never commit dumps.
2. Record backup metadata (digest, size, migration versions, row counts) via
   `POST /api/v1/operations/drills` (`kind: backup`) with an `operations.manage`
   principal.

## Restore verification drill

1. Create an isolated scratch database (never restore over production).
2. Restore with `pg_restore --no-owner --no-privileges` into the scratch DB.
3. Verify `schema_migrations` versions and metadata table counts match the
   source snapshot, and confirm `audit_events` still rejects UPDATE/DELETE.
4. Record the verified drill via `POST /api/v1/operations/drills`
   (`kind: restore_drill`, status `completed`).
5. Drop the scratch database and remove temporary dump artifacts.

## Outage recovery

- Restore into a new database, point `DATABASE_URL` at it through the secret
  manager, restart bootstrap/API/deployer and verify `/ready`.
- Check Flowable process/task data and audit immutability after restart.
- Alert `postgresql-backup-failed` means backup or restore verification failed;
  escalate to `platform-leads`.
