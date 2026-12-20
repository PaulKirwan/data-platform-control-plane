-- Zava acceptance feedback: asset layer metadata, governed source connections
-- and governed pipeline ingestion run history.

ALTER TABLE assets
    ADD COLUMN IF NOT EXISTS layer text
        CHECK (layer IN ('bronze', 'silver', 'gold', 'serving', 'platform'));

CREATE TABLE source_connections (
    id text PRIMARY KEY,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name text NOT NULL,
    engine text NOT NULL CHECK (engine IN ('postgresql')),
    host text NOT NULL,
    port integer NOT NULL CHECK (port BETWEEN 1 AND 65535),
    database_name text NOT NULL,
    schema_name text NOT NULL,
    username text NOT NULL,
    secret_ref text NOT NULL CHECK (secret_ref LIKE 'secret://%'),
    status text NOT NULL DEFAULT 'unvalidated'
        CHECK (status IN ('unvalidated', 'validated', 'failed')),
    validated_at timestamptz,
    last_error text,
    discovered_tables jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(discovered_tables) = 'array'),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, name)
);

CREATE INDEX source_connections_workspace_idx
    ON source_connections (workspace_id, created_at, id);

CREATE TABLE ingestion_runs (
    id text PRIMARY KEY,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    asset_id text NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    job text NOT NULL,
    dagster_run_id text,
    status text NOT NULL
        CHECK (status IN ('triggered', 'failed')),
    rationale text NOT NULL DEFAULT '',
    error text,
    triggered_by text NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ingestion_runs_asset_idx
    ON ingestion_runs (workspace_id, asset_id, created_at DESC, id);
