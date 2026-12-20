-- Stage 8: operational actions (break-glass, rotation, drills) and worker heartbeats.

CREATE TABLE operational_actions (
    id text PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN (
        'break_glass', 'secret_rotation', 'backup', 'restore_drill', 'chaos_drill'
    )),
    status text NOT NULL CHECK (status IN (
        'active', 'completed', 'failed', 'closed'
    )),
    actor_subject text NOT NULL,
    rationale text NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    expires_at timestamptz,
    closed_by text,
    closed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX operational_actions_kind_created_idx
    ON operational_actions (kind, created_at DESC);

CREATE TABLE worker_heartbeats (
    worker_id text PRIMARY KEY,
    service text NOT NULL,
    environment text NOT NULL,
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object')
);
