from __future__ import annotations

import psycopg
from psycopg.rows import dict_row


def test_deployment_target_and_cross_workspace_link_migration(pg_url):
    with psycopg.connect(pg_url, row_factory=dict_row) as conn:
        columns = {
            row["column_name"]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='deployment_targets'"
            ).fetchall()
        }
        assert {
            "kind",
            "logical",
            "region",
            "capabilities",
            "credentials_ref",
            "health_status",
            "health_checked_at",
            "quotas",
            "network_policy",
            "version",
            "updated_at",
        } <= columns
        table = conn.execute(
            "SELECT to_regclass('public.cross_workspace_link_requests') AS name"
        ).fetchone()
        assert table["name"] is not None
