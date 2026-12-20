-- Rollback Zava acceptance feedback migration.

DROP TABLE IF EXISTS ingestion_runs;
DROP TABLE IF EXISTS source_connections;

ALTER TABLE assets
    DROP COLUMN IF EXISTS layer;
