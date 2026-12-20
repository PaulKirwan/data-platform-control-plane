"""PostgreSQL backup/restore verification helpers.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-OPS
# @arch-rel: REL-API-DB-07

Uses `pg_dump` custom format and `pg_restore` with credentials passed to the
child process through libpq environment variables, never command-line
arguments or error output. Manifests capture digest, size, schema migration
versions and metadata table counts for restore verification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import psycopg
from psycopg.rows import dict_row

__all__ = [
    "BackupError",
    "BackupIntegrityError",
    "create_backup",
    "verify_backup",
    "restore_backup",
    "main",
]

METADATA_TABLES = (
    "projects",
    "workspaces",
    "assets",
    "service_principals",
    "deployments",
    "deployment_jobs",
    "deployment_plans",
    "deployment_actions",
    "deployment_approvals",
    "deployment_targets",
    "cross_workspace_link_requests",
    "operational_actions",
    "worker_heartbeats",
)


class BackupError(RuntimeError):
    """Raised when pg_dump/pg_restore execution fails (redacted reason)."""


class BackupIntegrityError(BackupError):
    """Raised when backup manifest, digest, schema or counts do not match."""


Runner = Callable[[list[str], Mapping[str, str]], Any]


def _default_runner(command: list[str], env: Mapping[str, str]) -> Any:
    return subprocess.run(
        command,
        env=dict(env),
        capture_output=True,
        text=True,
        check=False,
    )


def _libpq_env(database_url: str) -> dict[str, str]:
    parsed = urllib.parse.urlsplit(database_url)
    if parsed.scheme not in ("postgresql", "postgres"):
        raise BackupError("unsupported database URL scheme")
    env = dict(os.environ)
    env["PGHOST"] = parsed.hostname or "127.0.0.1"
    env["PGPORT"] = str(parsed.port or 5432)
    if parsed.username:
        env["PGUSER"] = urllib.parse.unquote(parsed.username)
    if parsed.password:
        env["PGPASSWORD"] = urllib.parse.unquote(parsed.password)
    env["PGDATABASE"] = parsed.path.lstrip("/") or "postgres"
    query = urllib.parse.parse_qs(parsed.query)
    if "sslmode" in query and query["sslmode"]:
        env["PGSSLMODE"] = query["sslmode"][0]
    return env


def _database_snapshot(database_url: str) -> dict[str, Any]:
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        versions = [
            str(row["version"])
            for row in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        ]
        counts: dict[str, int] = {}
        for table in METADATA_TABLES:
            row = conn.execute(f'SELECT count(*) AS count FROM "{table}"').fetchone()
            counts[table] = int(row["count"]) if row is not None else 0
    return {"schemaVersions": versions, "tableCounts": counts}


def create_backup(
    database_url: str,
    output_dir: str | Path,
    *,
    runner: Runner | None = None,
    pg_dump: str = "pg_dump",
    now: datetime | None = None,
) -> dict[str, Any]:
    run = runner or _default_runner
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    timestamp = moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_id = f"bkp-{uuid.uuid4().hex[:16]}"
    dump_name = f"control-plane-{timestamp}-{backup_id[4:12]}.dump"
    manifest_name = f"{dump_name}.manifest.json"
    dump_path = target_dir / dump_name
    snapshot = _database_snapshot(database_url)
    env = _libpq_env(database_url)
    command = [
        pg_dump,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(dump_path),
    ]
    result = run(command, env)
    if getattr(result, "returncode", 1) != 0:
        raise BackupError(
            f"pg_dump failed with exit code {getattr(result, 'returncode', 1)}"
        )
    if not dump_path.is_file():
        raise BackupError("pg_dump did not create the expected dump file")
    payload = dump_path.read_bytes()
    manifest: dict[str, Any] = {
        "backupId": backup_id,
        "createdAt": moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "format": "postgresql-custom",
        "dumpFile": dump_name,
        "manifestFile": manifest_name,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "sizeBytes": len(payload),
        "schemaVersions": snapshot["schemaVersions"],
        "tableCounts": snapshot["tableCounts"],
    }
    manifest_path = target_dir / manifest_name
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def verify_backup(manifest_path: str | Path) -> dict[str, Any]:
    path = Path(manifest_path)
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupIntegrityError(
            "backup manifest is missing or invalid"
        ) from exc
    if not isinstance(manifest, dict) or not isinstance(
        manifest.get("dumpFile"), str
    ):
        raise BackupIntegrityError("backup manifest is malformed")
    dump_path = path.parent / manifest["dumpFile"]
    if not dump_path.is_file():
        raise BackupIntegrityError("backup dump file is missing")
    payload = dump_path.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    if digest != manifest.get("sha256"):
        raise BackupIntegrityError("backup dump digest mismatch")
    if len(payload) != manifest.get("sizeBytes"):
        raise BackupIntegrityError("backup dump size mismatch")
    return manifest


def restore_backup(
    manifest_path: str | Path,
    target_database_url: str,
    *,
    runner: Runner | None = None,
    pg_restore: str = "pg_restore",
) -> dict[str, Any]:
    path = Path(manifest_path)
    manifest = verify_backup(path)
    dump_path = path.parent / manifest["dumpFile"]
    run = runner or _default_runner
    env = _libpq_env(target_database_url)
    command = [
        pg_restore,
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        str(dump_path),
    ]
    result = run(command, env)
    if getattr(result, "returncode", 1) != 0:
        raise BackupError(
            f"pg_restore failed with exit code {getattr(result, 'returncode', 1)}"
        )
    restored = _database_snapshot(target_database_url)
    if (
        restored["schemaVersions"] != manifest.get("schemaVersions")
        or restored["tableCounts"] != manifest.get("tableCounts")
    ):
        raise BackupIntegrityError(
            "restored database schema versions or metadata counts do not match backup manifest"
        )
    return {
        "verified": True,
        "manifest": manifest,
        "restored": restored,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    backup_parser = sub.add_parser("backup")
    backup_parser.add_argument("--database-url", required=True)
    backup_parser.add_argument("--output-dir", required=True)
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("manifest")
    restore_parser = sub.add_parser("restore")
    restore_parser.add_argument("manifest")
    restore_parser.add_argument("--target-database-url", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            manifest = create_backup(args.database_url, args.output_dir)
            print(
                f"BACKUP-OK id={manifest['backupId']} sha256={manifest['sha256']} "
                f"bytes={manifest['sizeBytes']}"
            )
        elif args.command == "verify":
            manifest = verify_backup(args.manifest)
            print(
                f"BACKUP-VERIFY-OK id={manifest['backupId']} "
                f"sha256={manifest['sha256']}"
            )
        else:
            report = restore_backup(args.manifest, args.target_database_url)
            print(
                f"BACKUP-RESTORE-OK id={report['manifest']['backupId']} "
                f"verified={report['verified']}"
            )
    except BackupError as exc:
        print(f"BACKUP-FAILED error={exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
