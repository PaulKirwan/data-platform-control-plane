#!/usr/bin/env python3
"""Live Stage 8 operational hardening drill.

Verifies readiness probes, SLO/alert operations status, RBAC, audited
break-glass activation/closure, audited secret rotation records, a real
PostgreSQL pg_dump/pg_restore drill into a scratch database (schema versions,
metadata counts and restored audit immutability), deployer worker heartbeat
freshness and a Flowable outage fail-closed/recovery chaos drill. Temporary
dump files and scratch databases are removed; no secrets are printed.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

_E2E_PATH = Path(__file__).with_name("control-plane-e2e.py")
_spec = importlib.util.spec_from_file_location("control_plane_e2e", _E2E_PATH)
e2e = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(e2e)

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = REPO_ROOT / "iac" / "compose.yaml"
EXPECTED_VERSION = "1.0.0"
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


def compose(*args: str, input_data: bytes | None = None, text: bool = True):
    command = ["docker", "compose", "-f", str(COMPOSE_FILE), *args]
    return subprocess.run(
        command,
        input=input_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=text,
        check=False,
    )


def _psql_in_postgres(
    database: str, sql: str, *, database_is_env: bool = False
) -> subprocess.CompletedProcess[str]:
    db_expr = '"$POSTGRES_DB"' if database_is_env else database
    return compose(
        "exec",
        "-T",
        "postgres",
        "sh",
        "-c",
        f'psql -U "$POSTGRES_USER" -d {db_expr} -v ON_ERROR_STOP=1 -At -F "|"',
        input_data=sql,
        text=True,
    )


def _snapshot(database: str, *, database_is_env: bool = False) -> dict[str, Any]:
    parts = [
        "SELECT 'schema_migrations', coalesce(string_agg(version, ',' ORDER BY version), '') FROM schema_migrations"
    ]
    for table in METADATA_TABLES:
        parts.append(
            f"SELECT '{table}', count(*)::text FROM {table}"
        )
    parts.append("SELECT 'audit_events', count(*)::text FROM audit_events")
    result = _psql_in_postgres(
        database, "\nUNION ALL\n".join(parts) + ";\n", database_is_env=database_is_env
    )
    if result.returncode != 0:
        raise e2e.StepError(
            f"database snapshot failed for {database}: {result.stderr.strip()[:300]}"
        )
    values: dict[str, str] = {}
    for line in result.stdout.splitlines():
        if "|" not in line:
            continue
        key, value = line.split("|", 1)
        values[key] = value
    return {
        "schemaVersions": values.get("schema_migrations", ""),
        "counts": {table: int(values.get(table, "0")) for table in METADATA_TABLES},
        "auditEvents": int(values.get("audit_events", "0")),
    }


def _wait_ready(
    api_url: str, *, expected_status: int, timeout: float, action: str
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        status, payload = e2e.http("GET", f"{api_url}/ready")
        last = (status, payload)
        if status == expected_status:
            return payload
        time.sleep(2.0)
    raise e2e.StepError(
        f"{action} timed out waiting for /ready HTTP {expected_status}; last={last[0] if isinstance(last, tuple) else last}"
    )


def _audit_actions(api_url: str, token: str) -> list[dict[str, Any]]:
    status, payload = e2e.http(
        "GET", f"{api_url}/api/v1/audit/events?limit=200", token=token
    )
    e2e.expect(status, {200}, payload, "list audit events")
    return list(payload.get("events") or [])


def main() -> int:
    api_url = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
    dex_url = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
    timeout = float(os.environ.get("OPERATIONS_E2E_TIMEOUT", "120"))
    admin = e2e.dex_password_token(dex_url, "admin@data-platform.local")
    approver = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    builder = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    scratch = f"control_plane_restore_{uuid.uuid4().hex[:10]}"
    scratch_created = False
    flowable_stopped = False
    try:
        # 1. Health and readiness probes.
        status, health = e2e.http("GET", f"{api_url}/health")
        e2e.expect(status, {200}, health, "health probe")
        assert health["version"] == EXPECTED_VERSION, health
        status, ready = e2e.http("GET", f"{api_url}/ready")
        ready_payload = e2e.expect(status, {200}, ready, "readiness probe")
        assert ready_payload["status"] == "ok", ready_payload
        deps = {item["name"]: item["status"] for item in ready_payload["dependencies"]}
        assert deps == {
            "database": "healthy",
            "workflow_engine": "healthy",
            "identity_provider": "healthy",
        }, deps
        assert "postgresql://" not in json.dumps(ready_payload).lower()
        print("OK /health version=1.0.0 and /ready dependencies healthy")

        # 2. SLO/alert operations status and RBAC.
        status, status_payload = e2e.http(
            "GET", f"{api_url}/api/v1/operations/status", token=approver
        )
        operations_status = e2e.expect(status, {200}, status_payload, "operations status")
        assert operations_status["ready"] is True
        services = {item["service"] for item in operations_status["slos"]}
        assert {
            "control-plane-api",
            "control-plane-deployer",
            "postgresql",
            "flowable",
            "oidc-idp",
            "deployment-adapters",
        } <= services, services
        assert operations_status["alerts"]
        assert all(item["route"] == "platform-alerts" for item in operations_status["alerts"])
        status, denied_payload = e2e.http(
            "GET", f"{api_url}/api/v1/operations/status", token=builder
        )
        assert status == 403, (status, denied_payload)
        print("OK SLO/alert operations status and RBAC")

        # 3. Audited break-glass activation/closure.
        status, activated_payload = e2e.http(
            "POST",
            f"{api_url}/api/v1/operations/break-glass",
            token=admin,
            json_body={
                "rationale": "operations-e2e incident drill",
                "scope": "read_only_diagnostics",
                "durationMinutes": 15,
            },
        )
        activated = e2e.expect(status, {201}, activated_payload, "break-glass activation")
        assert activated["status"] == "active"
        status, closed_payload = e2e.http(
            "POST",
            f"{api_url}/api/v1/operations/break-glass/{activated['id']}/close",
            token=admin,
            json_body={"rationale": "operations-e2e drill recovered"},
        )
        closed = e2e.expect(status, {200}, closed_payload, "break-glass closure")
        assert closed["status"] == "closed"
        print(f"OK break-glass audit activate/close id={activated['id']}")

        # 4. Audited secret rotation record with reference only.
        status, rotation_payload = e2e.http(
            "POST",
            f"{api_url}/api/v1/operations/rotations",
            token=admin,
            json_body={
                "secretRef": "secret://control-plane/git-webhook",
                "rotationType": "secret",
                "rationale": "operations-e2e rotation record",
                "metadata": {"previousVersion": 1, "newVersion": 2},
            },
        )
        rotation = e2e.expect(status, {201}, rotation_payload, "rotation record")
        assert rotation["metadata"]["secretRef"] == "secret://control-plane/git-webhook"
        print(f"OK rotation record id={rotation['id']}")

        # 6. Deployer worker heartbeat freshness.
        deadline = time.monotonic() + 20.0
        worker_fresh = False
        workers: list[dict[str, Any]] = []
        while time.monotonic() < deadline:
            status, status_payload = e2e.http(
                "GET", f"{api_url}/api/v1/operations/status", token=approver
            )
            e2e.expect(status, {200}, status_payload, "operations status worker check")
            workers = list(status_payload.get("workers") or [])
            if any(
                item.get("service") == "control-plane-deployer"
                and item.get("stale") is False
                for item in workers
            ):
                worker_fresh = True
                break
            time.sleep(2.0)
        assert worker_fresh, workers
        print("OK deployer worker heartbeat fresh")

        # 5. Real pg_dump / pg_restore verification drill into a scratch database.
        source_before = _snapshot("", database_is_env=True)
        dump = compose(
            "exec",
            "-T",
            "postgres",
            "sh",
            "-c",
            'pg_dump -U "$POSTGRES_USER" -Fc -d "$POSTGRES_DB"',
            text=False,
        )
        if dump.returncode != 0:
            raise e2e.StepError(
                "pg_dump failed: " + dump.stderr.decode(errors="replace")[:300]
            )
        dump_bytes = dump.stdout
        digest = hashlib.sha256(dump_bytes).hexdigest()
        assert len(dump_bytes) > 0
        with tempfile.TemporaryDirectory(prefix="control-plane-ops-") as tmp:
            dump_path = Path(tmp) / "control-plane.dump"
            dump_path.write_bytes(dump_bytes)
            assert dump_path.stat().st_size == len(dump_bytes)
            status, backup_payload = e2e.http(
                "POST",
                f"{api_url}/api/v1/operations/drills",
                token=admin,
                json_body={
                    "kind": "backup",
                    "status": "completed",
                    "rationale": "operations-e2e pg_dump backup",
                    "metadata": {
                        "digest": digest,
                        "sizeBytes": len(dump_bytes),
                        "schemaVersions": source_before["schemaVersions"],
                    },
                },
            )
            backup_action = e2e.expect(status, {201}, backup_payload, "backup drill record")
            create = _psql_in_postgres(
                "postgres", f'CREATE DATABASE "{scratch}";\n'
            )
            if create.returncode != 0:
                raise e2e.StepError("scratch database creation failed")
            scratch_created = True
            restore = compose(
                "exec",
                "-T",
                "postgres",
                "sh",
                "-c",
                f'pg_restore -U "$POSTGRES_USER" -d "{scratch}" '
                "--no-owner --no-privileges --exit-on-error",
                input_data=dump_bytes,
                text=False,
            )
            if restore.returncode != 0:
                raise e2e.StepError(
                    "pg_restore failed: "
                    + restore.stderr.decode(errors="replace")[:300]
                )
            restored = _snapshot(scratch)
            assert restored["schemaVersions"] == source_before["schemaVersions"]
            assert restored["counts"] == source_before["counts"], (
                restored["counts"],
                source_before["counts"],
            )
            assert restored["auditEvents"] >= source_before["auditEvents"]
            trigger = compose(
                "exec",
                "-T",
                "postgres",
                "sh",
                "-c",
                f'psql -U "$POSTGRES_USER" -d "{scratch}" -v ON_ERROR_STOP=1',
                input_data=(
                    "UPDATE audit_events SET outcome = 'tampered' "
                    "WHERE event_id = (SELECT event_id FROM audit_events LIMIT 1);\n"
                ),
                text=True,
            )
            assert trigger.returncode != 0, "restored audit_events was mutable"
            status, restored_payload = e2e.http(
                "POST",
                f"{api_url}/api/v1/operations/drills",
                token=admin,
                json_body={
                    "kind": "restore_drill",
                    "status": "completed",
                    "rationale": "operations-e2e scratch restore verified",
                    "metadata": {
                        "digest": digest,
                        "sizeBytes": len(dump_bytes),
                        "verified": True,
                        "schemaVersions": restored["schemaVersions"],
                        "metadataCounts": restored["counts"],
                    },
                },
            )
            restore_action = e2e.expect(
                status, {201}, restored_payload, "restore drill record"
            )
            print(
                f"OK backup/restore drill backup={backup_action['id']} "
                f"restore={restore_action['id']} bytes={len(dump_bytes)}"
            )

        # 7. Chaos/failure drill: Flowable outage fails closed and recovers.
        stop = compose("stop", "flowable")
        if stop.returncode != 0:
            raise e2e.StepError("failed to stop Flowable for chaos drill")
        flowable_stopped = True
        degraded = _wait_ready(
            api_url,
            expected_status=503,
            timeout=30.0,
            action="Flowable outage readiness",
        )
        degraded_deps = {
            item["name"]: item["status"] for item in degraded["dependencies"]
        }
        assert degraded_deps["workflow_engine"] == "unhealthy", degraded_deps
        status, tasks_payload = e2e.http(
            "GET", f"{api_url}/api/v1/workflows/tasks", token=approver
        )
        assert status == 503, (status, tasks_payload)
        assert status != 200
        start = compose("start", "flowable")
        if start.returncode != 0:
            raise e2e.StepError("failed to restart Flowable after chaos drill")
        flowable_stopped = False
        recovered = _wait_ready(
            api_url,
            expected_status=200,
            timeout=max(timeout, 120.0),
            action="Flowable recovery readiness",
        )
        assert recovered["status"] == "ok"
        status, tasks_ok = e2e.http(
            "GET", f"{api_url}/api/v1/workflows/tasks", token=approver
        )
        e2e.expect(status, {200}, tasks_ok, "workflow tasks after recovery")
        status, chaos_payload = e2e.http(
            "POST",
            f"{api_url}/api/v1/operations/drills",
            token=admin,
            json_body={
                "kind": "chaos_drill",
                "status": "completed",
                "rationale": "operations-e2e Flowable outage fail-closed/recovery",
                "metadata": {
                    "dependency": "flowable",
                    "failClosed": True,
                    "recovered": True,
                },
            },
        )
        chaos_action = e2e.expect(status, {201}, chaos_payload, "chaos drill record")
        print(f"OK Flowable chaos fail-closed/recovery drill={chaos_action['id']}")

        # 8. Audit trail contains all operations actions without secret values.
        events = _audit_actions(api_url, approver)
        actions = {event["action"] for event in events}
        for required in (
            "operations.break_glass.activated",
            "operations.break_glass.closed",
            "operations.secret_rotation.recorded",
            "operations.drill.recorded",
        ):
            assert required in actions, required
        serialized = json.dumps(events)
        assert "operations-e2e" in serialized
        status, final_status = e2e.http(
            "GET", f"{api_url}/api/v1/operations/status", token=admin
        )
        e2e.expect(status, {200}, final_status, "final operations status")
        final_kinds = {item["kind"] for item in final_status["recentActions"]}
        assert {"break_glass", "secret_rotation", "backup", "restore_drill", "chaos_drill"} <= final_kinds
        print("OK operations audit trail and recent actions")
        print("OPERATIONS-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - never print tokens/secrets
        print(f"OPERATIONS-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        if flowable_stopped:
            compose("start", "flowable")
        if scratch_created:
            try:
                _psql_in_postgres(
                    "postgres",
                    f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE);\n',
                )
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    raise SystemExit(main())
