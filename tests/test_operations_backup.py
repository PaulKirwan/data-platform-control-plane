from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from control_plane.operations.backup import (
    BackupError,
    BackupIntegrityError,
    create_backup,
    restore_backup,
    verify_backup,
)


class FakePgRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.fail = False
        self.stderr = ""

    def __call__(self, command, env):
        self.calls.append((list(command), dict(env)))
        if self.fail:
            return SimpleNamespace(returncode=1, stdout="", stderr=self.stderr)
        if command[0].endswith("pg_dump"):
            file_index = command.index("--file") + 1
            Path(command[file_index]).write_bytes(b"PGDMP-fake-backup-bytes")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_create_verify_and_restore_backup_checks_digest_counts_and_redacts_errors(
    pg_url, tmp_path
):
    runner = FakePgRunner()
    manifest = create_backup(pg_url, tmp_path, runner=runner)
    assert manifest["format"] == "postgresql-custom"
    assert manifest["sha256"] == hashlib.sha256(
        b"PGDMP-fake-backup-bytes"
    ).hexdigest()
    assert manifest["sizeBytes"] == len(b"PGDMP-fake-backup-bytes")
    assert manifest["schemaVersions"]
    assert "projects" in manifest["tableCounts"]
    assert "operational_actions" in manifest["tableCounts"]
    manifest_path = tmp_path / manifest["manifestFile"]
    assert manifest_path.is_file()
    stored = json.loads(manifest_path.read_text())
    assert stored["backupId"] == manifest["backupId"]
    assert "--file" in runner.calls[0][0]
    assert pg_url not in " ".join(runner.calls[0][0])
    assert runner.calls[0][1]["PGPASSWORD"] or "PGHOST" in runner.calls[0][1]

    # Restore verifies the dump digest and compares restored metadata counts.
    report = restore_backup(manifest_path, pg_url, runner=runner)
    assert report["verified"] is True
    assert report["manifest"]["sha256"] == manifest["sha256"]
    assert any(call[0][0].endswith("pg_restore") for call in runner.calls)
    assert pg_url not in " ".join(runner.calls[1][0])

    # Tampered dump is rejected before calling pg_restore.
    dump_path = tmp_path / manifest["dumpFile"]
    dump_path.write_bytes(b"tampered")
    with pytest.raises(BackupIntegrityError, match="digest|hash|mismatch"):
        verify_backup(manifest_path)
    calls_before = len(runner.calls)
    with pytest.raises(BackupIntegrityError):
        restore_backup(manifest_path, pg_url, runner=runner)
    assert len(runner.calls) == calls_before

    # Failures never echo the database URL/password.
    manifest_two = create_backup(pg_url, tmp_path / "second", runner=FakePgRunner())
    failing = FakePgRunner()
    failing.fail = True
    failing.stderr = f"connection failed for {pg_url} password=top-secret"
    with pytest.raises(BackupError) as excinfo:
        create_backup(pg_url, tmp_path / "third", runner=failing)
    assert "top-secret" not in str(excinfo.value)
    assert pg_url not in str(excinfo.value)
    assert manifest_two["sha256"]
