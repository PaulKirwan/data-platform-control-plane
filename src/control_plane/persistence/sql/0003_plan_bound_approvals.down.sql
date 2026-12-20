DROP INDEX IF EXISTS workflow_instances_deployment_idx;

ALTER TABLE deployment_approvals
    DROP COLUMN IF EXISTS plan_hash;

ALTER TABLE deployments
    DROP COLUMN IF EXISTS executed_as_kind,
    DROP COLUMN IF EXISTS initiator_kind;
