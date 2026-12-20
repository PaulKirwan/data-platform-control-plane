from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from control_plane.observability.audit import PostgresAuditStore
from control_plane.persistence.migrations import (
    MigrationChecksumError,
    apply_migrations,
    migration_status,
    rollback_all,
)
from tests.pg_helpers import require_database

EXPECTED_TABLES = {
    "schema_migrations",
    "projects",
    "workspaces",
    "assets",
    "asset_links",
    "project_profiles",
    "security_group_bindings",
    "profile_registries",
    "service_principals",
    "deployment_targets",
    "deployments",
    "audit_events",
    "trust_snapshots",
    "git_connections",
    "git_syncs",
    "git_webhook_deliveries",
    "workflow_definitions",
    "workflow_instances",
    "deployment_jobs",
    "deployment_plans",
    "deployment_actions",
    "deployment_approvals",
    "project_proposals",
    "project_versions",
    "project_promotions",
}


def test_apply_migrations_is_idempotent_and_rolls_back_cleanly():
    url = require_database()
    with psycopg.connect(url) as conn:
        rollback_all(conn)
        conn.commit()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        applied = apply_migrations(conn)
        assert applied
        tables = {
            row["table_name"]
            for row in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public'"
            ).fetchall()
        }
        assert EXPECTED_TABLES <= tables
        status = migration_status(conn)
        assert [item["version"] for item in status] == applied
        # Second run is a no-op.
        assert apply_migrations(conn) == []
        rollback_all(conn)
        remaining = {
            row["table_name"]
            for row in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public'"
            ).fetchall()
        }
        assert "projects" not in remaining
        assert "audit_events" not in remaining
        # Re-apply after rollback succeeds.
        assert apply_migrations(conn) == applied


def test_migration_checksum_tampering_is_rejected():
    url = require_database()
    with psycopg.connect(url) as conn:
        rollback_all(conn)
        conn.commit()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        apply_migrations(conn)
        conn.execute(
            "UPDATE schema_migrations SET checksum = %s WHERE version = %s",
            ("0" * 64, migration_status(conn)[0]["version"]),
        )
        conn.commit()
        try:
            apply_migrations(conn)
        except MigrationChecksumError:
            pass
        else:
            raise AssertionError("tampered migration checksum was accepted")


def test_audit_events_are_append_only_and_reconstruct_event():
    url = require_database()
    with psycopg.connect(url) as conn:
        rollback_all(conn)
        conn.commit()
    with psycopg.connect(url, row_factory=dict_row) as conn:
        apply_migrations(conn)
    store = PostgresAuditStore(url)
    event = {
        "event_version": "1.0",
        "event_id": "evt-pg-1",
        "timestamp": "2026-12-19T12:00:00Z",
        "service": "control-plane-api",
        "environment": "test",
        "action": "asset.created",
        "resource": {"type": "asset", "id": "orders-db"},
        "outcome": "success",
        "initiator": {"subject": "alice", "kind": "user"},
        "executed_as": {"subject": "product-orders-deploy", "kind": "service_principal"},
        "project_profiles": [{"name": "builder", "version": "1.0"}],
        "rationale": "create governed asset",
        "correlation_id": "corr-1",
        "metadata": {"workspace": "production"},
    }
    store.append(event)
    assert store.list_recent() == [event]
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            try:
                cur.execute("UPDATE audit_events SET outcome = 'tampered'")
            except psycopg.Error:
                conn.rollback()
            else:
                raise AssertionError("audit_events update was allowed")
            try:
                cur.execute("DELETE FROM audit_events")
            except psycopg.Error:
                conn.rollback()
            else:
                raise AssertionError("audit_events delete was allowed")
