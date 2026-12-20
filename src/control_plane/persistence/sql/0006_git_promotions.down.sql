DROP INDEX IF EXISTS project_promotions_project_idx;
DROP TABLE IF EXISTS project_promotions;

DROP TABLE IF EXISTS project_versions;

DROP INDEX IF EXISTS project_proposals_project_idx;
DROP TABLE IF EXISTS project_proposals;

DELETE FROM git_syncs WHERE provider IN ('forgejo', 'gitea');

ALTER TABLE git_syncs
    DROP CONSTRAINT IF EXISTS git_syncs_provider_check;
ALTER TABLE git_syncs
    ADD CONSTRAINT git_syncs_provider_check
        CHECK (provider IN ('github', 'gitlab', 'generic'));

DELETE FROM git_connections WHERE provider IN ('forgejo', 'gitea');

ALTER TABLE git_connections
    DROP CONSTRAINT IF EXISTS git_connections_provider_check;
ALTER TABLE git_connections
    ADD CONSTRAINT git_connections_provider_check
        CHECK (provider IN ('github', 'gitlab', 'generic'));

ALTER TABLE projects
    DROP COLUMN IF EXISTS delivery_mode;
