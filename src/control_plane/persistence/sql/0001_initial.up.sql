-- Control-plane Stage 2 initial metadata schema.
-- Forward migration; keeps audit events append-only and records Git/workflow
-- provenance explicitly. Credentials are references only, never inline data.

CREATE TABLE projects (
    id text PRIMARY KEY,
    name text NOT NULL UNIQUE,
    owner text NOT NULL,
    description text NOT NULL DEFAULT '',
    project_profile text NOT NULL,
    source_provider text,
    source_repository text,
    source_manifest_path text,
    source_default_branch text,
    last_synced_commit text,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE workspaces (
    id text PRIMARY KEY,
    project_id text NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name text NOT NULL,
    environment text NOT NULL,
    logical_isolation boolean NOT NULL DEFAULT true,
    deployment_target_id text,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project_id, name)
);

CREATE TABLE assets (
    id text PRIMARY KEY,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name text NOT NULL,
    kind text NOT NULL CHECK (kind IN (
        'database', 'stream', 'logging', 'report',
        'web_interface', 'pipeline', 'component', 'agent_tool'
    )),
    description text NOT NULL DEFAULT '',
    owner text NOT NULL,
    classification text NOT NULL CHECK (classification IN (
        'public', 'internal', 'confidential', 'restricted'
    )),
    freshness_sla text NOT NULL,
    schema_version text NOT NULL,
    contract text NOT NULL,
    project_profile text NOT NULL,
    service_principal text NOT NULL,
    configuration jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(configuration) = 'object'),
    trust jsonb NOT NULL CHECK (jsonb_typeof(trust) = 'object'),
    source_provider text,
    source_repository text,
    source_manifest_path text,
    source_commit_sha text,
    deployment_id text,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX assets_workspace_idx ON assets (workspace_id);

CREATE TABLE asset_links (
    asset_id text NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('source', 'destination')),
    target_asset_id text NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    protocol text,
    data_classification text,
    description text,
    PRIMARY KEY (asset_id, role, target_asset_id),
    CHECK (asset_id <> target_asset_id)
);

CREATE TABLE profile_registries (
    version text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE project_profiles (
    name text NOT NULL,
    version text NOT NULL,
    description text NOT NULL DEFAULT '',
    permissions jsonb NOT NULL CHECK (jsonb_typeof(permissions) = 'array'),
    PRIMARY KEY (name, version)
);

CREATE TABLE security_group_bindings (
    registry_version text NOT NULL REFERENCES profile_registries(version) ON DELETE CASCADE,
    group_name text NOT NULL,
    profile_name text NOT NULL,
    profile_version text NOT NULL,
    PRIMARY KEY (registry_version, group_name, profile_name),
    FOREIGN KEY (profile_name, profile_version)
        REFERENCES project_profiles(name, version)
);

CREATE TABLE service_principals (
    name text PRIMARY KEY,
    project_id text NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    purpose text NOT NULL CHECK (purpose IN ('deploy', 'runtime', 'serve', 'custom')),
    project_profile text NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deployment_targets (
    id text PRIMARY KEY,
    name text NOT NULL,
    kind text NOT NULL DEFAULT 'logical',
    logical boolean NOT NULL DEFAULT true,
    configuration jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(configuration) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deployments (
    id text PRIMARY KEY,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    action text NOT NULL CHECK (action IN ('plan', 'apply', 'rollback')),
    status text NOT NULL CHECK (status IN (
        'queued', 'planning', 'planned', 'awaiting_approval',
        'applying', 'applied', 'failed', 'rolled_back'
    )),
    initiator text NOT NULL,
    executed_as text NOT NULL,
    target_revision text,
    rationale text,
    plan_hash text,
    summary text,
    source_commit text,
    source_repository text,
    source_manifest_path text,
    process_instance_id text,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX deployments_workspace_idx ON deployments (workspace_id);

CREATE TABLE audit_events (
    seq bigserial PRIMARY KEY,
    event_version text NOT NULL,
    event_id text NOT NULL UNIQUE,
    occurred_at timestamptz NOT NULL,
    service text NOT NULL,
    environment text NOT NULL,
    action text NOT NULL,
    resource_type text NOT NULL,
    resource_id text NOT NULL,
    outcome text NOT NULL,
    initiator_subject text NOT NULL,
    initiator_kind text NOT NULL,
    executed_as_subject text NOT NULL,
    executed_as_kind text NOT NULL,
    project_profiles jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(project_profiles) = 'array'),
    rationale text,
    correlation_id text NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX audit_events_occurred_idx ON audit_events (occurred_at DESC, seq DESC);
CREATE INDEX audit_events_action_idx ON audit_events (action);

CREATE OR REPLACE FUNCTION control_plane_audit_immutable()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_events_immutable
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION control_plane_audit_immutable();

CREATE TABLE trust_snapshots (
    id text PRIMARY KEY,
    asset_id text NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    observed_at timestamptz NOT NULL,
    source_timestamp timestamptz,
    source_system text,
    last_successful_run timestamptz,
    quality_status text NOT NULL DEFAULT 'unknown'
        CHECK (quality_status IN ('passing', 'failing', 'unknown')),
    health_status text NOT NULL DEFAULT 'unknown'
        CHECK (health_status IN ('healthy', 'degraded', 'unhealthy', 'unknown')),
    runtime_upstream jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(runtime_upstream) = 'array'),
    checks jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(checks) = 'array'),
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX trust_snapshots_asset_idx
    ON trust_snapshots (asset_id, observed_at DESC, created_at DESC);

CREATE TABLE git_connections (
    provider text NOT NULL CHECK (provider IN ('github', 'gitlab', 'generic')),
    repository text NOT NULL,
    manifest_path text NOT NULL,
    credentials_ref text,
    default_branch text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (provider, repository)
);

CREATE TABLE git_syncs (
    id text PRIMARY KEY,
    project_id text REFERENCES projects(id) ON DELETE SET NULL,
    provider text NOT NULL CHECK (provider IN ('github', 'gitlab', 'generic')),
    repository text NOT NULL,
    ref text NOT NULL DEFAULT '',
    commit_sha text NOT NULL DEFAULT '',
    manifest_path text NOT NULL,
    action text NOT NULL CHECK (action IN ('sync', 'plan', 'apply')),
    status text NOT NULL CHECK (status IN (
        'queued', 'syncing', 'synced', 'planned', 'applied', 'failed'
    )),
    deployment_id text,
    requested_by text,
    rationale text,
    error text,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE git_webhook_deliveries (
    provider text NOT NULL,
    delivery_id text NOT NULL,
    event_type text NOT NULL,
    payload_sha256 text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL,
    sync_id text REFERENCES git_syncs(id) ON DELETE SET NULL,
    PRIMARY KEY (provider, delivery_id)
);

CREATE TABLE workflow_definitions (
    process_key text NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    resource_name text NOT NULL,
    deployment_id text NOT NULL,
    checksum text NOT NULL,
    deployed_by text NOT NULL,
    deployed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (process_key, version)
);

CREATE TABLE workflow_instances (
    process_instance_id text PRIMARY KEY,
    process_definition_key text NOT NULL,
    process_definition_version integer NOT NULL,
    deployment_id text REFERENCES deployments(id) ON DELETE SET NULL,
    workspace_id text,
    business_key text NOT NULL,
    status text NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    started_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
