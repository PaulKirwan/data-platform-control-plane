UPDATE ingestion_runs SET status = 'triggered'
WHERE status IN ('running', 'success');
ALTER TABLE ingestion_runs
    DROP CONSTRAINT IF EXISTS ingestion_runs_status_check;
ALTER TABLE ingestion_runs
    ADD CONSTRAINT ingestion_runs_status_check
    CHECK (status IN ('triggered', 'failed'));

UPDATE transformation_runs SET status = 'triggered'
WHERE status IN ('running', 'success');
ALTER TABLE transformation_runs
    DROP CONSTRAINT IF EXISTS transformation_runs_status_check;
ALTER TABLE transformation_runs
    ADD CONSTRAINT transformation_runs_status_check
    CHECK (status IN ('triggered', 'failed'));
