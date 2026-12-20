ALTER TABLE deployment_plans
    DROP COLUMN IF EXISTS deployment_target_id;

DROP INDEX IF EXISTS cross_workspace_link_requests_asset_idx;
DROP TABLE IF EXISTS cross_workspace_link_requests;

ALTER TABLE deployment_targets
    DROP COLUMN IF EXISTS updated_at,
    DROP COLUMN IF EXISTS version,
    DROP COLUMN IF EXISTS network_policy,
    DROP COLUMN IF EXISTS quotas,
    DROP COLUMN IF EXISTS health_checked_at,
    DROP COLUMN IF EXISTS health_status,
    DROP COLUMN IF EXISTS credentials_ref,
    DROP COLUMN IF EXISTS capabilities,
    DROP COLUMN IF EXISTS region;
