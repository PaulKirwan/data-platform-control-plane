"""Versioned SQL migrations for the control-plane metadata store.

# @arch-id: SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA
# @arch-rel: REL-API-DB-01

Each migration has committed forward and rollback SQL plus a SHA-256 checksum
recorded in ``schema_migrations``. Applying migrations is idempotent; a
checksum mismatch fails closed instead of silently drifting.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import psycopg
from psycopg.rows import dict_row

MIGRATIONS_DIR = Path(__file__).resolve().parent / "sql"


class MigrationError(RuntimeError):
    pass


class MigrationChecksumError(MigrationError):
    pass


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    up_sql: str
    down_sql: str
    checksum: str


def load_migrations(directory: str | Path | None = None) -> list[Migration]:
    base = Path(directory) if directory is not None else MIGRATIONS_DIR
    if not base.is_dir():
        raise MigrationError(f"migrations directory not found: {base}")
    migrations: list[Migration] = []
    for up_path in sorted(base.glob("*.up.sql")):
        stem = up_path.name[: -len(".up.sql")]
        if "_" in stem:
            version, name = stem.split("_", 1)
        else:
            version, name = stem, stem
        down_path = base / f"{stem}.down.sql"
        if not down_path.is_file():
            raise MigrationError(f"rollback SQL missing for migration {stem}")
        up_sql = up_path.read_text(encoding="utf-8")
        down_sql = down_path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(up_sql.encode("utf-8")).hexdigest()
        migrations.append(
            Migration(
                version=version,
                name=name,
                up_sql=up_sql,
                down_sql=down_sql,
                checksum=checksum,
            )
        )
    if not migrations:
        raise MigrationError(f"no migrations found in {base}")
    return migrations


def _ensure_tracking_table(conn: psycopg.Connection[Any]) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version text PRIMARY KEY,
            name text NOT NULL,
            checksum text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def _table_exists(conn: psycopg.Connection[Any], table: str) -> bool:
    row = conn.execute(
        "SELECT to_regclass(%s) AS name", (f"public.{table}",)
    ).fetchone()
    if row is None:
        return False
    if isinstance(row, dict):
        return row.get("name") is not None
    return row[0] is not None


def _row_dict(row: Any, columns: Sequence[str]) -> dict[str, Any]:
    if isinstance(row, Mapping):
        return dict(row)
    return {column: value for column, value in zip(columns, row)}


def migration_status(
    conn: psycopg.Connection[Any],
) -> list[dict[str, Any]]:
    if not _table_exists(conn, "schema_migrations"):
        return []
    rows = conn.execute(
        "SELECT version, name, checksum, applied_at "
        "FROM schema_migrations ORDER BY version"
    ).fetchall()
    return [
        _row_dict(row, ("version", "name", "checksum", "applied_at"))
        for row in rows
    ]


def apply_migrations(
    conn: psycopg.Connection[Any],
    *,
    directory: str | Path | None = None,
) -> list[str]:
    """Apply pending migrations in version order; return newly applied versions."""
    migrations = load_migrations(directory)
    _ensure_tracking_table(conn)
    applied_rows = conn.execute(
        "SELECT version, name, checksum FROM schema_migrations ORDER BY version"
    ).fetchall()
    applied = {
        str(item["version"]): item
        for item in (
            _row_dict(row, ("version", "name", "checksum"))
            for row in applied_rows
        )
    }
    newly_applied: list[str] = []
    for migration in migrations:
        existing = applied.get(migration.version)
        if existing is not None:
            if existing.get("checksum") != migration.checksum:
                raise MigrationChecksumError(
                    f"migration {migration.version} checksum mismatch: "
                    f"recorded {existing.get('checksum')} != {migration.checksum}"
                )
            if existing.get("name") != migration.name:
                raise MigrationChecksumError(
                    f"migration {migration.version} name mismatch"
                )
            continue
        conn.execute(migration.up_sql)
        conn.execute(
            "INSERT INTO schema_migrations (version, name, checksum) "
            "VALUES (%s, %s, %s)",
            (migration.version, migration.name, migration.checksum),
        )
        newly_applied.append(migration.version)
    return newly_applied


def rollback_all(
    conn: psycopg.Connection[Any],
    *,
    directory: str | Path | None = None,
) -> list[str]:
    """Apply rollback SQL for all recorded migrations in reverse order."""
    if not _table_exists(conn, "schema_migrations"):
        return []
    migrations = {item.version: item for item in load_migrations(directory)}
    rows = conn.execute(
        "SELECT version FROM schema_migrations ORDER BY version DESC"
    ).fetchall()
    rolled_back: list[str] = []
    for row in rows:
        version = str(_row_dict(row, ("version",))["version"])
        migration = migrations.get(version)
        if migration is None:
            raise MigrationError(
                f"applied migration {version} has no local migration file"
            )
        conn.execute(migration.down_sql)
        conn.execute(
            "DELETE FROM schema_migrations WHERE version = %s", (version,)
        )
        rolled_back.append(version)
    return rolled_back
