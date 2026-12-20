-- Zava feedback 018: reconcile run statuses with Dagster final outcomes.

ALTER TABLE ingestion_runs
    DROP CONSTRAINT IF EXISTS ingestion_runs_status_check;
ALTER TABLE ingestion_runs
    ADD CONSTRAINT ingestion_runs_status_check
    CHECK (status IN ('triggered', 'running', 'success', 'failed'));

ALTER TABLE transformation_runs
    DROP CONSTRAINT IF EXISTS transformation_runs_status_check;
ALTER TABLE transformation_runs
    ADD CONSTRAINT transformation_runs_status_check
    CHECK (status IN ('triggered', 'running', 'success', 'failed'));
