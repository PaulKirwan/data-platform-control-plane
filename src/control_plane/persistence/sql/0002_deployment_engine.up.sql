-- Stage 4 durable deployment engine tables.

CREATE TABLE deployment_jobs (
    id text PRIMARY KEY,
    deployment_id text NOT NULL REFERENCES deployments(id) ON DELETE CASCADE,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    action text NOT NULL CHECK (action IN ('plan', 'apply', 'rollback')),
    status text NOT NULL CHECK (status IN (
        'queued', 'awaiting_approval', 'leased', 'running',
        'retrying', 'succeeded', 'failed', 'cancelled'
    )),
    lease_owner text,
    lease_expires_at timestamptz,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts integer NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    payload jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(payload) = 'object'),
    result jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(result) = 'object'),
    error text,
    started_at timestamptz,
    finished_at timestamptz,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (deployment_id, action)
);

CREATE INDEX deployment_jobs_queue_idx
    ON deployment_jobs (status, created_at, id);
CREATE INDEX deployment_jobs_deployment_idx
    ON deployment_jobs (deployment_id);

CREATE TABLE deployment_plans (
    deployment_id text PRIMARY KEY REFERENCES deployments(id) ON DELETE CASCADE,
    workspace_id text NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    plan_hash text NOT NULL,
    steps jsonb NOT NULL CHECK (jsonb_typeof(steps) = 'array'),
    gate_result jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(gate_result) = 'object'),
    summary text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deployment_actions (
    id text PRIMARY KEY,
    deployment_id text NOT NULL REFERENCES deployments(id) ON DELETE CASCADE,
    step_id text NOT NULL,
    asset_id text NOT NULL,
    operation text NOT NULL,
    status text NOT NULL CHECK (status IN (
        'succeeded', 'noop', 'failed', 'rolled_back'
    )),
    before_state jsonb,
    after_state jsonb,
    executed_as text NOT NULL,
    error text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX deployment_actions_deployment_idx
    ON deployment_actions (deployment_id, created_at, id);

CREATE TABLE deployment_approvals (
    id text PRIMARY KEY,
    deployment_id text NOT NULL REFERENCES deployments(id) ON DELETE CASCADE,
    task_id text NOT NULL,
    approver_subject text NOT NULL,
    decision text NOT NULL CHECK (decision IN ('approved', 'rejected')),
    rationale text,
    process_instance_id text,
    process_definition_key text,
    process_definition_version integer,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX deployment_approvals_deployment_idx
    ON deployment_approvals (deployment_id, created_at, id);
