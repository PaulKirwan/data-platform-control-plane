from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from control_plane.persistence.migrate import main
from control_plane.persistence.migrations import rollback_all
from tests.pg_helpers import require_database


def test_migrate_cli_applies_migrations_and_reports_status(monkeypatch, capsys):
    url = require_database()
    with psycopg.connect(url) as conn:
        rollback_all(conn)
        conn.commit()
    monkeypatch.setenv("DATABASE_URL", url)
    assert main([]) == 0
    output = capsys.readouterr().out
    assert "MIGRATIONS-OK" in output
    with psycopg.connect(url, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT to_regclass('public.audit_events') AS name"
        ).fetchone()
    assert row["name"] is not None
    monkeypatch.delenv("DATABASE_URL")
    assert main([]) == 2
