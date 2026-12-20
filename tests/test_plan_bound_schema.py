from __future__ import annotations

import psycopg
from psycopg.rows import dict_row


def test_plan_bound_migration_columns_and_index(pg_url):
    with psycopg.connect(pg_url, row_factory=dict_row) as conn:
        columns = {
            (row["table_name"], row["column_name"])
            for row in conn.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_name IN ('deployments', 'deployment_approvals')"
            ).fetchall()
        }
        assert ("deployments", "initiator_kind") in columns
        assert ("deployments", "executed_as_kind") in columns
        assert ("deployment_approvals", "plan_hash") in columns
        indexes = {
            row["indexname"]
            for row in conn.execute(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'workflow_instances'"
            ).fetchall()
        }
        assert "workflow_instances_deployment_idx" in indexes
