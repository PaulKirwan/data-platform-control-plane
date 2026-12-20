-- Stage 7: deployment target metadata, isolation hooks and cross-workspace link approvals.

ALTER TABLE deployment_targets
    ADD COLUMN region text NOT NULL DEFAULT 'local',
    ADD COLUMN capabilities jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(capabilities) = 'array'),
    ADD COLUMN credentials_ref text,
    ADD COLUMN health_status text NOT NULL DEFAULT 'unknown'
        CHECK (health_status IN ('healthy', 'degraded', 'unhealthy', 'unknown')),
    ADD COLUMN health_checked_at timestamptz,
    ADD COLUMN quotas jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(quotas) = 'object'),
    ADD COLUMN network_policy jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(network_policy) = 'object'),
    ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();

UPDATE deployment_targets
SET health_status = 'healthy'
WHERE kind = 'logical' AND health_status = 'unknown';

CREATE TABLE cross_workspace_link_requests (
    id text PRIMARY KEY,
    asset_id text NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    target_asset_id text NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('source', 'destination')),
    protocol text,
    data_classification text NOT NULL CHECK (data_classification IN (
        'public', 'internal', 'confidential', 'restricted'
    )),
    rationale text NOT NULL,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending', 'approved', 'rejected'
    )),
    requested_by text NOT NULL,
    approved_by text,
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz
);

ALTER TABLE deployment_plans
    ADD COLUMN deployment_target_id text;

CREATE INDEX cross_workspace_link_requests_asset_idx
    ON cross_workspace_link_requests (asset_id, target_asset_id, role, status);
