-- Phase 5.3: plan-bound approvals, actor kinds and workflow history index.

ALTER TABLE deployments
    ADD COLUMN initiator_kind text NOT NULL DEFAULT 'user',
    ADD COLUMN executed_as_kind text NOT NULL DEFAULT 'user';

ALTER TABLE deployment_approvals
    ADD COLUMN plan_hash text;

CREATE INDEX workflow_instances_deployment_idx
    ON workflow_instances (deployment_id);
