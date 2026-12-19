"""Apply control-plane SQL migrations from DATABASE_URL.

# @arch-id: SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA
# @arch-rel: REL-API-DB-01

Usage:
    DATABASE_URL=postgresql://... python3 -m control_plane.persistence.migrate
"""
from __future__ import annotations

import os
import sys
from typing import Sequence

import psycopg
from psycopg.rows import dict_row

from .migrations import apply_migrations, migration_status


def main(argv: Sequence[str] | None = None) -> int:
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2
    try:
        with psycopg.connect(dsn, row_factory=dict_row) as conn:
            applied = apply_migrations(conn)
            conn.commit()
            status = migration_status(conn)
    except Exception as exc:  # noqa: BLE001 - CLI reports failure without secrets
        print(
            f"MIGRATIONS-FAILED error={exc.__class__.__name__}",
            file=sys.stderr,
        )
        return 1
    versions = ",".join(item["version"] for item in status)
    print(
        f"MIGRATIONS-OK applied={','.join(applied) or '-'} "
        f"versions={versions} total={len(status)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
