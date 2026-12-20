-- Phase E: project delivery modes, Git proposals, immutable versions and UI-managed promotions.

ALTER TABLE projects
    ADD COLUMN delivery_mode text NOT NULL DEFAULT 'ui-managed'
        CHECK (delivery_mode IN ('git-managed', 'ui-managed'));

ALTER TABLE git_connections
    DROP CONSTRAINT IF EXISTS git_connections_provider_check;
ALTER TABLE git_connections
    ADD CONSTRAINT git_connections_provider_check
        CHECK (provider IN ('github', 'gitlab', 'generic', 'forgejo', 'gitea'));

ALTER TABLE git_syncs
    DROP CONSTRAINT IF EXISTS git_syncs_provider_check;
ALTER TABLE git_syncs
    ADD CONSTRAINT git_syncs_provider_check
        CHECK (provider IN ('github', 'gitlab', 'generic', 'forgejo', 'gitea'));

CREATE TABLE project_proposals (
    id text PRIMARY KEY,
    project_id text NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    provider text NOT NULL,
    repository text NOT NULL,
    branch text NOT NULL,
    base_branch text NOT NULL,
    base_commit_sha text NOT NULL,
    commit_sha text NOT NULL,
    manifest_path text NOT NULL,
    title text NOT NULL,
    body text NOT NULL DEFAULT '',
    pull_request_number integer,
    pull_request_url text,
    pipeline_status text NOT NULL DEFAULT 'unknown',
    drift jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(drift) = 'object'),
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX project_proposals_project_idx
    ON project_proposals (project_id, created_at DESC);

CREATE TABLE project_versions (
    id text PRIMARY KEY,
    project_id text NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version text NOT NULL,
    sequence integer NOT NULL CHECK (sequence >= 1),
    desired_state jsonb NOT NULL
        CHECK (jsonb_typeof(desired_state) = 'object'),
    sha256 text NOT NULL,
    source_environment text,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, version),
    UNIQUE (project_id, sequence)
);

CREATE TABLE project_promotions (
    id text PRIMARY KEY,
    project_id text NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version text,
    environment text NOT NULL CHECK (environment IN ('develop', 'uat', 'production')),
    source_environment text,
    action text NOT NULL CHECK (action IN ('apply', 'rollback')),
    status text NOT NULL DEFAULT 'pending_approval' CHECK (status IN (
        'pending_approval', 'applied', 'failed', 'rejected', 'rolled_back'
    )),
    rationale text NOT NULL,
    diff jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(diff) = 'object'),
    platform_deployment_id text,
    plan_hash text,
    requested_by text NOT NULL,
    approved_by text,
    result jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(result) = 'object'),
    error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX project_promotions_project_idx
    ON project_promotions (project_id, created_at DESC);
