-- Zava feedback 015: governed Silver/Gold transformation run history.

CREATE TABLE transformation_runs (
    id text PRIMARY KEY,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    target text NOT NULL CHECK (target IN ('silver', 'gold')),
    job text NOT NULL,
    dagster_run_id text,
    status text NOT NULL CHECK (status IN ('triggered', 'failed')),
    rationale text NOT NULL DEFAULT '',
    error text,
    triggered_by text NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX transformation_runs_workspace_idx
    ON transformation_runs (workspace_id, created_at DESC, id DESC);
