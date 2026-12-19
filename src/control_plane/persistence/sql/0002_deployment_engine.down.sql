-- Rollback for 0002_deployment_engine.

DROP TABLE IF EXISTS deployment_approvals CASCADE;
DROP TABLE IF EXISTS deployment_actions CASCADE;
DROP TABLE IF EXISTS deployment_plans CASCADE;
DROP TABLE IF EXISTS deployment_jobs CASCADE;
