# Runbook — Flowable workflow engine

## Symptoms

- Alert `flowable-unavailable`; `/ready` reports `workflow_engine` unhealthy;
  approval/deployment requests return 503 `workflow_unavailable` and
  deployments fail closed (never auto-approved).

## Triage

1. Verify Flowable container health and management endpoint
   `/flowable-rest/service/management/engine`.
2. Check PostgreSQL availability and Flowable database schema migration status
   (`FLOWABLE_DATABASE_SCHEMA_UPDATE=true` on reference compose; production
   upgrades follow backup + versioned migration playbook).
3. Confirm control-plane credentials and URLs for process/external APIs are
   present via secret references; never print passwords.
4. After restart, verify bootstrap process definitions and in-flight process
   instances/tasks; do not manually mark failed approvals approved.

## Upgrade and rollback

- Back up PostgreSQL first; deploy matching Flowable image/JDK/Spring patch.
- Verify bundled BPMN definitions are versioned and new process instances bind
  the expected definition version; in-flight instances remain on their prior
  version. Roll back image only with a verified database restore.
