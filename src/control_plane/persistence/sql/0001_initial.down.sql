-- Rollback for 0001_initial.

DROP TABLE IF EXISTS workflow_instances CASCADE;
DROP TABLE IF EXISTS workflow_definitions CASCADE;
DROP TABLE IF EXISTS git_webhook_deliveries CASCADE;
DROP TABLE IF EXISTS git_syncs CASCADE;
DROP TABLE IF EXISTS git_connections CASCADE;
DROP TABLE IF EXISTS trust_snapshots CASCADE;
DROP TRIGGER IF EXISTS audit_events_immutable ON audit_events;
DROP TABLE IF EXISTS audit_events CASCADE;
DROP FUNCTION IF EXISTS control_plane_audit_immutable();
DROP TABLE IF EXISTS deployments CASCADE;
DROP TABLE IF EXISTS deployment_targets CASCADE;
DROP TABLE IF EXISTS service_principals CASCADE;
DROP TABLE IF EXISTS security_group_bindings CASCADE;
DROP TABLE IF EXISTS project_profiles CASCADE;
DROP TABLE IF EXISTS profile_registries CASCADE;
DROP TABLE IF EXISTS asset_links CASCADE;
DROP TABLE IF EXISTS assets CASCADE;
DROP TABLE IF EXISTS workspaces CASCADE;
DROP TABLE IF EXISTS projects CASCADE;
