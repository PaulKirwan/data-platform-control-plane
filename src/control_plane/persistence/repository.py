"""PostgreSQL repository for the control-plane metadata store.

# @arch-id: SYS-CONTROL-PLANE.CNT-DB
# @arch-id: SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA
# @arch-rel: REL-API-DB-01
# @arch-rel: REL-API-DB-02
# @arch-rel: REL-API-DB-03
# @arch-rel: REL-API-DB-04
# @arch-rel: REL-API-DB-05
# @arch-rel: REL-API-DB-07

All persistence is parameterized, transactional and versioned. Assets and
workspaces carry optimistic version columns; manifest import and asset link
updates run in a single transaction so partially imported Git state is never
visible. Credentials are stored as references only.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol

import psycopg
from psycopg.errors import ForeignKeyViolation, UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..core.errors import ConflictError, NotFoundError, ValidationError


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _json(value: Any) -> Jsonb:
    return Jsonb(value if value is not None else {})


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


def _opt_iso(value: Any) -> Any:
    if value is None:
        return None
    return _iso(value)


class ControlPlaneRepository(Protocol):
    def create_project(self, data: Mapping[str, Any]) -> dict[str, Any]: ...
    def get_project(self, project_id: str) -> dict[str, Any] | None: ...
    def list_projects(self) -> list[dict[str, Any]]: ...
    def update_project(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def delete_project(self, project_id: str) -> None: ...
    def create_service_principal(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def list_service_principals(self, project_id: str) -> list[dict[str, Any]]: ...

    def create_source_connection(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_source_connection(
        self, connection_id: str
    ) -> dict[str, Any] | None: ...
    def list_source_connections(
        self, workspace_id: str
    ) -> list[dict[str, Any]]: ...
    def update_source_connection_validation(
        self,
        connection_id: str,
        *,
        status: str,
        validated_at: str | None = None,
        last_error: str | None = None,
    ) -> dict[str, Any]: ...
    def update_source_connection_tables(
        self,
        connection_id: str,
        discovered_tables: list[dict[str, Any]],
    ) -> dict[str, Any]: ...

    def create_ingestion_run(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def update_ingestion_run(
        self, run_id: str, **fields: Any
    ) -> dict[str, Any]: ...
    def get_ingestion_run(self, run_id: str) -> dict[str, Any] | None: ...
    def list_ingestion_runs(
        self, workspace_id: str, asset_id: str | None = None
    ) -> list[dict[str, Any]]: ...

    def create_transformation_run(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def update_transformation_run(
        self, run_id: str, **fields: Any
    ) -> dict[str, Any]: ...
    def get_transformation_run(self, run_id: str) -> dict[str, Any] | None: ...
    def list_transformation_runs(
        self, workspace_id: str
    ) -> list[dict[str, Any]]: ...

    def create_workspace(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None: ...
    def list_workspaces(self, project_id: str) -> list[dict[str, Any]]: ...

    def create_asset(
        self,
        workspace_id: str,
        asset: Mapping[str, Any],
        *,
        provenance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]: ...
    def get_asset(self, asset_id: str) -> dict[str, Any] | None: ...
    def list_assets(self, workspace_id: str) -> list[dict[str, Any]]: ...
    def list_all_assets(self) -> list[dict[str, Any]]: ...
    def update_asset(
        self,
        asset_id: str,
        asset: Mapping[str, Any],
        *,
        expected_version: int,
    ) -> dict[str, Any]: ...

    def save_trust_snapshot(
        self, asset_id: str, snapshot: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def latest_trust_snapshot(self, asset_id: str) -> dict[str, Any] | None: ...
    def list_trust_snapshots(self, asset_id: str) -> list[dict[str, Any]]: ...

    def create_deployment(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_deployment(self, deployment_id: str) -> dict[str, Any] | None: ...
    def list_deployments(self, workspace_id: str) -> list[dict[str, Any]]: ...
    def update_deployment(
        self, deployment_id: str, **fields: Any
    ) -> dict[str, Any]: ...

    def save_workflow_definition(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def list_workflow_definitions(self) -> list[dict[str, Any]]: ...
    def save_workflow_instance(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_workflow_instance(
        self, process_instance_id: str
    ) -> dict[str, Any] | None: ...
    def list_workflow_instances(
        self, deployment_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]: ...
    def update_workflow_instance(
        self, process_instance_id: str, **fields: Any
    ) -> dict[str, Any]: ...

    def create_git_connection(self, data: Mapping[str, Any]) -> dict[str, Any]: ...
    def get_git_connection(
        self, provider: str, repository: str
    ) -> dict[str, Any] | None: ...
    def create_git_sync(self, data: Mapping[str, Any]) -> dict[str, Any]: ...
    def get_git_sync(self, sync_id: str) -> dict[str, Any] | None: ...
    def update_git_sync(self, sync_id: str, **fields: Any) -> dict[str, Any]: ...
    def record_webhook_delivery(
        self,
        provider: str,
        delivery_id: str,
        *,
        event_type: str,
        payload_sha256: str,
        status: str,
        sync_id: str | None = None,
    ) -> bool: ...
    def get_webhook_delivery(
        self, provider: str, delivery_id: str
    ) -> dict[str, Any] | None: ...
    def update_project_repository(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def create_project_proposal(
        self, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_project_proposal(
        self, proposal_id: str, project_id: str | None = None
    ) -> dict[str, Any] | None: ...
    def list_project_proposals(
        self, project_id: str
    ) -> list[dict[str, Any]]: ...
    def update_project_proposal(
        self, proposal_id: str, **fields: Any
    ) -> dict[str, Any]: ...
    def create_project_version(
        self,
        project_id: str,
        *,
        desired_state: Mapping[str, Any],
        sha256: str,
        source_environment: str | None,
        created_by: str,
    ) -> dict[str, Any]: ...
    def get_project_version(
        self, project_id: str, version: str
    ) -> dict[str, Any] | None: ...
    def list_project_versions(
        self, project_id: str
    ) -> list[dict[str, Any]]: ...
    def create_project_promotion(
        self, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_project_promotion(
        self, promotion_id: str, project_id: str | None = None
    ) -> dict[str, Any] | None: ...
    def list_project_promotions(
        self, project_id: str
    ) -> list[dict[str, Any]]: ...
    def update_project_promotion(
        self, promotion_id: str, **fields: Any
    ) -> dict[str, Any]: ...

    def create_deployment_job(
        self,
        deployment_id: str,
        workspace_id: str,
        action: str,
        *,
        status: str = "queued",
        max_attempts: int = 3,
        payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]: ...
    def get_deployment_job(self, job_id: str) -> dict[str, Any] | None: ...
    def list_deployment_jobs(
        self, deployment_id: str | None = None
    ) -> list[dict[str, Any]]: ...
    def claim_next_deployment_job(
        self, worker_id: str, lease_seconds: int = 60
    ) -> dict[str, Any] | None: ...
    def claim_deployment_job(
        self,
        deployment_id: str,
        worker_id: str,
        *,
        action: str | None = None,
        lease_seconds: int = 60,
    ) -> dict[str, Any] | None: ...
    def update_deployment_job(
        self, job_id: str, **fields: Any
    ) -> dict[str, Any]: ...
    def release_deployment_job(
        self, deployment_id: str
    ) -> dict[str, Any] | None: ...
    def fail_deployment_jobs(
        self, deployment_id: str, error: str
    ) -> list[dict[str, Any]]: ...

    def save_deployment_plan(
        self,
        deployment_id: str,
        workspace_id: str,
        plan: Mapping[str, Any],
    ) -> dict[str, Any]: ...
    def get_deployment_plan(
        self, deployment_id: str
    ) -> dict[str, Any] | None: ...
    def record_deployment_action(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def list_deployment_actions(
        self, deployment_id: str
    ) -> list[dict[str, Any]]: ...
    def latest_applied_deployment(
        self,
        workspace_id: str,
        *,
        exclude_deployment_id: str | None = None,
    ) -> dict[str, Any] | None: ...
    def save_deployment_approval(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_deployment_approvals(
        self, deployment_id: str
    ) -> list[dict[str, Any]]: ...
    def get_service_principal(
        self, name: str
    ) -> dict[str, Any] | None: ...

    def apply_manifest(
        self,
        manifest: Mapping[str, Any],
        provenance: Mapping[str, Any],
    ) -> dict[str, Any]: ...
    def sync_profile_registry(self, registry: Any) -> None: ...
    def ping(self) -> bool: ...
    def record_operational_action(
        self,
        *,
        kind: str,
        status: str,
        actor_subject: str,
        rationale: str,
        metadata: Mapping[str, Any] | None = None,
        expires_at: str | None = None,
    ) -> dict[str, Any]: ...
    def get_operational_action(self, action_id: str) -> dict[str, Any] | None: ...
    def list_operational_actions(
        self, *, kind: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]: ...
    def close_operational_action(
        self,
        action_id: str,
        *,
        closed_by: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]: ...
    def record_worker_heartbeat(
        self,
        worker_id: str,
        *,
        service: str,
        environment: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]: ...
    def list_worker_heartbeats(self) -> list[dict[str, Any]]: ...


class PostgresRepository:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def ping(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
        return bool(row and row["ok"] == 1)

    # ------------------------------------------------------------------
    # Projects and workspaces
    # ------------------------------------------------------------------
    @staticmethod
    def _project_record(
        conn: psycopg.Connection[Any], row: Mapping[str, Any]
    ) -> dict[str, Any]:
        workspace_rows = conn.execute(
            "SELECT id FROM workspaces WHERE project_id = %s "
            "ORDER BY created_at, id",
            (row["id"],),
        ).fetchall()
        credentials_ref = None
        if row.get("source_provider") and row.get("source_repository"):
            connection = conn.execute(
                "SELECT credentials_ref FROM git_connections "
                "WHERE provider = %s AND repository = %s",
                (row["source_provider"], row["source_repository"]),
            ).fetchone()
            if connection is not None:
                credentials_ref = connection.get("credentials_ref")
        source_fields = {
            "provider": row.get("source_provider"),
            "repository": row.get("source_repository"),
            "manifestPath": row.get("source_manifest_path"),
            "defaultBranch": row.get("source_default_branch"),
            "credentialsRef": credentials_ref,
            "lastSyncedCommit": row.get("last_synced_commit"),
        }
        source = (
            {key: value for key, value in source_fields.items() if value is not None}
            if any(value is not None for value in source_fields.values())
            else None
        )
        return {
            "id": row["id"],
            "name": row["name"],
            "owner": row["owner"],
            "description": row.get("description", ""),
            "projectProfile": row["project_profile"],
            "deliveryMode": row.get("delivery_mode", "ui-managed"),
            "source": source,
            "workspaceIds": [item["id"] for item in workspace_rows],
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_project(self, data: Mapping[str, Any]) -> dict[str, Any]:
        project_id = new_id("proj")
        now = utc_now()
        with self._connect() as conn:
            try:
                row = conn.execute(
                    """
                    INSERT INTO projects (
                        id, name, owner, description, project_profile,
                        delivery_mode, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        project_id,
                        data["name"],
                        data["owner"],
                        data.get("description", ""),
                        data["projectProfile"],
                        str(data.get("deliveryMode") or "ui-managed"),
                        now,
                        now,
                    ),
                ).fetchone()
            except UniqueViolation as exc:
                raise ConflictError(
                    f"project name {data['name']!r} already exists"
                ) from exc
            assert row is not None
            return self._project_record(conn, row)

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = %s", (project_id,)
            ).fetchone()
            if row is None:
                return None
            return self._project_record(conn, row)

    def list_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM projects ORDER BY created_at, id"
            ).fetchall()
            return [self._project_record(conn, row) for row in rows]

    def update_project(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        with self._connect() as conn:
            try:
                row = conn.execute(
                    """
                    UPDATE projects SET
                        name = %s, owner = %s, description = %s,
                        project_profile = %s,
                        version = version + 1, updated_at = now()
                    WHERE id = %s RETURNING *
                    """,
                    (
                        data["name"],
                        data["owner"],
                        data.get("description", ""),
                        data["projectProfile"],
                        project_id,
                    ),
                ).fetchone()
            except UniqueViolation as exc:
                raise ConflictError(
                    f"project name {data['name']!r} already exists"
                ) from exc
            if row is None:
                raise NotFoundError(f"project {project_id!r} not found")
            return self._project_record(conn, row)

    def delete_project(self, project_id: str) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "DELETE FROM projects WHERE id = %s RETURNING id", (project_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError(f"project {project_id!r} not found")

    @staticmethod
    def _service_principal_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "name": row["name"],
            "projectId": row["project_id"],
            "purpose": row["purpose"],
            "projectProfile": row["project_profile"],
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_service_principal(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM projects WHERE id = %s", (project_id,)
            ).fetchone() is None:
                raise NotFoundError(f"project {project_id!r} not found")
            try:
                row = conn.execute(
                    """
                    INSERT INTO service_principals (
                        name, project_id, purpose, project_profile,
                        created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        data["name"],
                        project_id,
                        data["purpose"],
                        data["projectProfile"],
                        now,
                        now,
                    ),
                ).fetchone()
            except UniqueViolation as exc:
                raise ConflictError(
                    f"service principal {data['name']!r} already exists"
                ) from exc
            assert row is not None
            return self._service_principal_record(row)

    def list_service_principals(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM service_principals WHERE project_id = %s "
                "ORDER BY created_at, name",
                (project_id,),
            ).fetchall()
            return [self._service_principal_record(row) for row in rows]

    @staticmethod
    def _workspace_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "projectId": row["project_id"],
            "name": row["name"],
            "environment": row["environment"],
            "logicalIsolation": bool(row["logical_isolation"]),
            "deploymentTargetId": row.get("deployment_target_id"),
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_workspace(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        workspace_id = new_id("ws")
        now = utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM projects WHERE id = %s", (project_id,)
            ).fetchone() is None:
                raise NotFoundError(f"project {project_id!r} not found")
            try:
                row = conn.execute(
                    """
                    INSERT INTO workspaces (
                        id, project_id, name, environment, logical_isolation,
                        deployment_target_id, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        workspace_id,
                        project_id,
                        data["name"],
                        data["environment"],
                        bool(data.get("logicalIsolation", True)),
                        data.get("deploymentTargetId"),
                        now,
                        now,
                    ),
                ).fetchone()
            except UniqueViolation as exc:
                raise ConflictError(
                    f"workspace name {data['name']!r} already exists in project"
                ) from exc
            assert row is not None
            return self._workspace_record(row)

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE id = %s", (workspace_id,)
            ).fetchone()
            return self._workspace_record(row) if row is not None else None

    def list_workspaces(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workspaces WHERE project_id = %s "
                "ORDER BY created_at, id",
                (project_id,),
            ).fetchall()
            return [self._workspace_record(row) for row in rows]

    def update_workspace_target(
        self, workspace_id: str, deployment_target_id: str | None
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE workspaces SET
                    deployment_target_id = %s,
                    version = version + 1, updated_at = now()
                WHERE id = %s RETURNING *
                """,
                (deployment_target_id, workspace_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"workspace {workspace_id!r} not found")
            return self._workspace_record(row)

    # ------------------------------------------------------------------
    # Deployment targets and cross-workspace links
    # ------------------------------------------------------------------
    @staticmethod
    def _deployment_target_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "logical": bool(row["logical"]),
            "region": row.get("region", "local"),
            "capabilities": list(row.get("capabilities") or []),
            "credentialsRef": row.get("credentials_ref"),
            "configuration": dict(row.get("configuration") or {}),
            "quotas": dict(row.get("quotas") or {}),
            "networkPolicy": dict(row.get("network_policy") or {}),
            "healthStatus": row.get("health_status", "unknown"),
            "healthCheckedAt": (
                _iso(row["health_checked_at"])
                if row.get("health_checked_at") is not None
                else None
            ),
            "version": row.get("version", 1),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_deployment_target(self, data: Mapping[str, Any]) -> dict[str, Any]:
        target_id = new_id("dt")
        now = utc_now()
        kind = str(data.get("kind", "logical"))
        logical = kind == "logical"
        health_status = str(
            data.get("healthStatus") or ("healthy" if logical else "unknown")
        )
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO deployment_targets (
                    id, name, kind, logical, region, capabilities,
                    credentials_ref, configuration, quotas, network_policy,
                    health_status, health_checked_at, version, created_at, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, 1, %s, %s
                ) RETURNING *
                """,
                (
                    target_id,
                    data["name"],
                    kind,
                    logical,
                    str(data.get("region") or "local"),
                    Jsonb(list(data.get("capabilities") or [])),
                    data.get("credentialsRef"),
                    Jsonb(dict(data.get("configuration") or {})),
                    Jsonb(dict(data.get("quotas") or {})),
                    Jsonb(dict(data.get("networkPolicy") or {})),
                    health_status,
                    data.get("healthCheckedAt"),
                    now,
                    now,
                ),
            ).fetchone()
            assert row is not None
            return self._deployment_target_record(row)

    def get_deployment_target(self, target_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM deployment_targets WHERE id = %s", (target_id,)
            ).fetchone()
            return self._deployment_target_record(row) if row is not None else None

    def list_deployment_targets(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM deployment_targets ORDER BY created_at, id"
            ).fetchall()
            return [self._deployment_target_record(row) for row in rows]

    def update_deployment_target(
        self, target_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        column_map = {
            "name": ("name", False),
            "kind": ("kind", False),
            "region": ("region", False),
            "capabilities": ("capabilities", True),
            "credentialsRef": ("credentials_ref", False),
            "configuration": ("configuration", True),
            "quotas": ("quotas", True),
            "networkPolicy": ("network_policy", True),
            "healthStatus": ("health_status", False),
            "healthCheckedAt": ("health_checked_at", False),
        }
        assignments: list[str] = []
        params: list[Any] = []
        for key, value in data.items():
            if key not in column_map:
                continue
            column, is_json = column_map[key]
            assignments.append(f"{column} = %s")
            params.append(Jsonb(value) if is_json else value)
        if "kind" in data:
            assignments.append("logical = %s")
            params.append(str(data["kind"]) == "logical")
        assignments.extend(["version = version + 1", "updated_at = now()"])
        params.append(target_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE deployment_targets SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                params,
            ).fetchone()
            if row is None:
                raise NotFoundError(f"deployment target {target_id!r} not found")
            return self._deployment_target_record(row)

    def delete_deployment_target(self, target_id: str) -> None:
        with self._connect() as conn:
            pinned = conn.execute(
                "SELECT 1 FROM workspaces WHERE deployment_target_id = %s LIMIT 1",
                (target_id,),
            ).fetchone()
            if pinned is not None:
                raise ConflictError(
                    "deployment target is still pinned to a workspace"
                )
            row = conn.execute(
                "DELETE FROM deployment_targets WHERE id = %s RETURNING id",
                (target_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"deployment target {target_id!r} not found")

    @staticmethod
    def _cross_workspace_link_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "assetId": row["asset_id"],
            "targetAssetId": row["target_asset_id"],
            "role": row["role"],
            "protocol": row.get("protocol"),
            "dataClassification": row["data_classification"],
            "rationale": row["rationale"],
            "status": row["status"],
            "requestedBy": row["requested_by"],
            "approvedBy": row.get("approved_by"),
            "createdAt": _iso(row["created_at"]),
            "decidedAt": (
                _iso(row["decided_at"]) if row.get("decided_at") is not None else None
            ),
        }

    def create_cross_workspace_link_request(
        self, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        request_id = new_id("cwl")
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO cross_workspace_link_requests (
                    id, asset_id, target_asset_id, role, protocol,
                    data_classification, rationale, status, requested_by, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', %s, now())
                RETURNING *
                """,
                (
                    request_id,
                    data["assetId"],
                    data["targetAssetId"],
                    data["role"],
                    data.get("protocol"),
                    data["dataClassification"],
                    data["rationale"],
                    data["requestedBy"],
                ),
            ).fetchone()
            assert row is not None
            return self._cross_workspace_link_record(row)

    def get_cross_workspace_link_request(
        self, request_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM cross_workspace_link_requests WHERE id = %s",
                (request_id,),
            ).fetchone()
            return self._cross_workspace_link_record(row) if row is not None else None

    def list_cross_workspace_link_requests(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM cross_workspace_link_requests "
                "ORDER BY created_at, id"
            ).fetchall()
            return [self._cross_workspace_link_record(row) for row in rows]

    def decide_cross_workspace_link_request(
        self,
        request_id: str,
        *,
        status: str,
        approved_by: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE cross_workspace_link_requests SET
                    status = %s, approved_by = %s, decided_at = now()
                WHERE id = %s RETURNING *
                """,
                (status, approved_by, request_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"cross-workspace link request {request_id!r} not found"
                )
            return self._cross_workspace_link_record(row)

    # ------------------------------------------------------------------
    # Operational actions and worker heartbeats
    # ------------------------------------------------------------------
    @staticmethod
    def _operational_action_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "kind": row["kind"],
            "status": row["status"],
            "actorSubject": row["actor_subject"],
            "rationale": row["rationale"],
            "metadata": dict(row.get("metadata") or {}),
            "expiresAt": _opt_iso(row.get("expires_at")),
            "closedBy": row.get("closed_by"),
            "closedAt": _opt_iso(row.get("closed_at")),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def record_operational_action(
        self,
        *,
        kind: str,
        status: str,
        actor_subject: str,
        rationale: str,
        metadata: Mapping[str, Any] | None = None,
        expires_at: str | None = None,
    ) -> dict[str, Any]:
        action_id = new_id("op")
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO operational_actions (
                    id, kind, status, actor_subject, rationale, metadata,
                    expires_at, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, now(), now())
                RETURNING *
                """,
                (
                    action_id,
                    kind,
                    status,
                    actor_subject,
                    rationale,
                    _json(dict(metadata or {})),
                    expires_at,
                ),
            ).fetchone()
            assert row is not None
            return self._operational_action_record(row)

    def get_operational_action(self, action_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM operational_actions WHERE id = %s", (action_id,)
            ).fetchone()
            return self._operational_action_record(row) if row is not None else None

    def list_operational_actions(
        self, *, kind: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 500))
        with self._connect() as conn:
            if kind is None:
                rows = conn.execute(
                    "SELECT * FROM operational_actions "
                    "ORDER BY created_at DESC, id DESC LIMIT %s",
                    (safe_limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM operational_actions WHERE kind = %s "
                    "ORDER BY created_at DESC, id DESC LIMIT %s",
                    (kind, safe_limit),
                ).fetchall()
            return [self._operational_action_record(row) for row in rows]

    def close_operational_action(
        self,
        action_id: str,
        *,
        closed_by: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE operational_actions SET
                    status = 'closed',
                    closed_by = %s,
                    closed_at = now(),
                    metadata = metadata || %s,
                    updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (closed_by, _json(dict(metadata or {})), action_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"operational action {action_id!r} not found")
            return self._operational_action_record(row)

    @staticmethod
    def _worker_heartbeat_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "workerId": row["worker_id"],
            "service": row["service"],
            "environment": row["environment"],
            "lastSeenAt": _iso(row["last_seen_at"]),
            "metadata": dict(row.get("metadata") or {}),
        }

    def record_worker_heartbeat(
        self,
        worker_id: str,
        *,
        service: str,
        environment: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO worker_heartbeats (
                    worker_id, service, environment, last_seen_at, metadata
                ) VALUES (%s, %s, %s, now(), %s)
                ON CONFLICT (worker_id) DO UPDATE SET
                    service = EXCLUDED.service,
                    environment = EXCLUDED.environment,
                    last_seen_at = now(),
                    metadata = EXCLUDED.metadata
                RETURNING *
                """,
                (worker_id, service, environment, _json(dict(metadata or {}))),
            ).fetchone()
            assert row is not None
            return self._worker_heartbeat_record(row)

    def list_worker_heartbeats(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM worker_heartbeats ORDER BY worker_id"
            ).fetchall()
            return [self._worker_heartbeat_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Assets and links
    # ------------------------------------------------------------------
    @staticmethod
    def _link_records(links: Any) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for link in links or []:
            if not isinstance(link, Mapping):
                continue
            item: dict[str, Any] = {
                "role": link["role"],
                "targetAssetId": link["targetAssetId"],
            }
            if link.get("protocol") is not None:
                item["protocol"] = link["protocol"]
            if link.get("dataClassification") is not None:
                item["dataClassification"] = link["dataClassification"]
            if link.get("description") is not None:
                item["description"] = link["description"]
            result.append(item)
        return result

    def _asset_record(
        self, conn: psycopg.Connection[Any], row: Mapping[str, Any]
    ) -> dict[str, Any]:
        link_rows = conn.execute(
            "SELECT role, target_asset_id, protocol, data_classification, description "
            "FROM asset_links WHERE asset_id = %s "
            "ORDER BY role, target_asset_id",
            (row["id"],),
        ).fetchall()
        links = []
        for link in link_rows:
            item: dict[str, Any] = {
                "role": link["role"],
                "targetAssetId": link["target_asset_id"],
            }
            if link.get("protocol") is not None:
                item["protocol"] = link["protocol"]
            if link.get("data_classification") is not None:
                item["dataClassification"] = link["data_classification"]
            if link.get("description") is not None:
                item["description"] = link["description"]
            links.append(item)
        provenance_fields = {
            "provider": row.get("source_provider"),
            "repository": row.get("source_repository"),
            "manifestPath": row.get("source_manifest_path"),
            "commitSha": row.get("source_commit_sha"),
            "deploymentId": row.get("deployment_id"),
        }
        provenance = {
            key: value
            for key, value in provenance_fields.items()
            if value is not None
        }
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row.get("description", ""),
            "kind": row["kind"],
            **({"layer": row["layer"]} if row.get("layer") is not None else {}),
            "workspaceId": row["workspace_id"],
            "projectId": row.get("project_id"),
            "owner": row["owner"],
            "classification": row["classification"],
            "freshnessSla": row["freshness_sla"],
            "schemaVersion": row["schema_version"],
            "contract": row["contract"],
            "projectProfile": row["project_profile"],
            "servicePrincipal": row["service_principal"],
            "configuration": row.get("configuration") or {},
            "trust": row.get("trust") or {},
            "links": links,
            "provenance": provenance,
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    _CLASSIFICATION_RANK = {
        "public": 0,
        "internal": 1,
        "confidential": 2,
        "restricted": 3,
    }

    def _validate_asset_links(
        self,
        conn: psycopg.Connection[Any],
        workspace_id: str,
        asset_id: str,
        links: Any,
        asset_classification: str | None = None,
    ) -> None:
        for index, link in enumerate(links or []):
            if not isinstance(link, Mapping):
                continue
            target = link.get("targetAssetId")
            if target == asset_id:
                raise ValidationError(
                    "asset link cannot target itself",
                    details=[
                        {
                            "path": f"links[{index}].targetAssetId",
                            "message": "asset link cannot target itself",
                        }
                    ],
                )
            row = conn.execute(
                "SELECT workspace_id, classification FROM assets WHERE id = %s",
                (target,),
            ).fetchone()
            if row is None:
                raise ValidationError(
                    f"link target {target!r} does not exist",
                    details=[
                        {
                            "path": f"links[{index}].targetAssetId",
                            "message": f"link target {target!r} does not exist",
                        }
                    ],
                )
            if row["workspace_id"] != workspace_id:
                current_row = conn.execute(
                    "SELECT classification FROM assets WHERE id = %s", (asset_id,)
                ).fetchone()
                current_classification = (
                    asset_classification
                    or (current_row["classification"] if current_row else "public")
                )
                target_classification = row["classification"]
                declared = link.get("dataClassification")
                role = link.get("role")
                if declared not in self._CLASSIFICATION_RANK:
                    raise ValidationError(
                        "cross-workspace link requires a valid dataClassification",
                        details=[
                            {
                                "path": f"links[{index}].dataClassification",
                                "message": "dataClassification is required for cross-workspace links",
                            }
                        ],
                    )
                minimum_rank = max(
                    self._CLASSIFICATION_RANK.get(current_classification, 0),
                    self._CLASSIFICATION_RANK.get(target_classification, 0),
                )
                if self._CLASSIFICATION_RANK[declared] < minimum_rank:
                    raise ValidationError(
                        "cross-workspace link classification is insufficient",
                        details=[
                            {
                                "path": f"links[{index}].dataClassification",
                                "message": "dataClassification must cover both assets",
                            }
                        ],
                    )
                approval = conn.execute(
                    """
                    SELECT data_classification FROM cross_workspace_link_requests
                    WHERE asset_id = %s AND target_asset_id = %s AND role = %s
                      AND status = 'approved'
                    ORDER BY decided_at DESC LIMIT 1
                    """,
                    (asset_id, target, role),
                ).fetchone()
                if approval is None:
                    raise ValidationError(
                        f"cross-workspace link to {target!r} requires an approved request",
                        details=[
                            {
                                "path": f"links[{index}].targetAssetId",
                                "message": "cross-workspace link requires an approved request",
                            }
                        ],
                    )
                if self._CLASSIFICATION_RANK[declared] < self._CLASSIFICATION_RANK.get(
                    approval["data_classification"], 0
                ):
                    raise ValidationError(
                        "cross-workspace link classification is below the approved request",
                        details=[
                            {
                                "path": f"links[{index}].dataClassification",
                                "message": "dataClassification must cover the approved request",
                            }
                        ],
                    )

    @staticmethod
    def _replace_links(
        conn: psycopg.Connection[Any],
        asset_id: str,
        links: Any,
    ) -> None:
        conn.execute("DELETE FROM asset_links WHERE asset_id = %s", (asset_id,))
        for link in links or []:
            if not isinstance(link, Mapping):
                continue
            try:
                conn.execute(
                    """
                    INSERT INTO asset_links (
                        asset_id, role, target_asset_id, protocol,
                        data_classification, description
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        asset_id,
                        link["role"],
                        link["targetAssetId"],
                        link.get("protocol"),
                        link.get("dataClassification"),
                        link.get("description"),
                    ),
                )
            except UniqueViolation as exc:
                raise ValidationError("duplicate asset link") from exc

    def create_asset(
        self,
        workspace_id: str,
        asset: Mapping[str, Any],
        *,
        provenance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        asset = dict(asset)
        if asset.get("workspaceId") != workspace_id:
            raise ValidationError(
                "asset workspaceId does not match the target workspace",
                details=[
                    {
                        "path": "workspaceId",
                        "message": "asset workspaceId must equal path workspaceId",
                    }
                ],
            )
        provenance = provenance or {}
        now = utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM workspaces WHERE id = %s", (workspace_id,)
            ).fetchone() is None:
                raise NotFoundError(f"workspace {workspace_id!r} not found")
            self._validate_asset_links(
                conn,
                workspace_id,
                str(asset["id"]),
                asset.get("links"),
                asset_classification=asset.get("classification"),
            )
            try:
                conn.execute(
                    """
                    INSERT INTO assets (
                        id, workspace_id, name, kind, layer, description, owner,
                        classification, freshness_sla, schema_version, contract,
                        project_profile, service_principal, configuration, trust,
                        source_provider, source_repository, source_manifest_path,
                        source_commit_sha, deployment_id, created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        asset["id"],
                        workspace_id,
                        asset["name"],
                        asset["kind"],
                        asset.get("layer"),
                        asset.get("description", ""),
                        asset["owner"],
                        asset["classification"],
                        asset["freshnessSla"],
                        asset["schemaVersion"],
                        asset["contract"],
                        asset["projectProfile"],
                        asset["servicePrincipal"],
                        _json(asset.get("configuration") or {}),
                        _json(asset.get("trust") or {}),
                        provenance.get("provider"),
                        provenance.get("repository"),
                        provenance.get("manifestPath"),
                        provenance.get("commitSha"),
                        provenance.get("deploymentId"),
                        now,
                        now,
                    ),
                )
            except UniqueViolation as exc:
                raise ConflictError(f"asset id {asset['id']!r} already exists") from exc
            self._replace_links(conn, str(asset["id"]), asset.get("links"))
            row = conn.execute(
                "SELECT a.*, w.project_id FROM assets a "
                "JOIN workspaces w ON w.id = a.workspace_id "
                "WHERE a.id = %s",
                (asset["id"],),
            ).fetchone()
            assert row is not None
            return self._asset_record(conn, row)

    def get_asset(self, asset_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT a.*, w.project_id FROM assets a "
                "JOIN workspaces w ON w.id = a.workspace_id WHERE a.id = %s",
                (asset_id,),
            ).fetchone()
            return self._asset_record(conn, row) if row is not None else None

    def list_assets(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT a.*, w.project_id FROM assets a "
                "JOIN workspaces w ON w.id = a.workspace_id "
                "WHERE a.workspace_id = %s ORDER BY a.created_at, a.id",
                (workspace_id,),
            ).fetchall()
            return [self._asset_record(conn, row) for row in rows]

    def list_all_assets(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT a.*, w.project_id FROM assets a "
                "JOIN workspaces w ON w.id = a.workspace_id ORDER BY a.id"
            ).fetchall()
            return [self._asset_record(conn, row) for row in rows]

    def update_asset(
        self,
        asset_id: str,
        asset: Mapping[str, Any],
        *,
        expected_version: int,
    ) -> dict[str, Any]:
        asset = dict(asset)
        with self._connect() as conn:
            current = conn.execute(
                "SELECT * FROM assets WHERE id = %s FOR UPDATE", (asset_id,)
            ).fetchone()
            if current is None:
                raise NotFoundError(f"asset {asset_id!r} not found")
            if current["version"] != expected_version:
                raise ConflictError(
                    "asset version conflict",
                    details={
                        "currentVersion": current["version"],
                        "expectedVersion": expected_version,
                    },
                )
            if asset.get("id") != asset_id:
                raise ValidationError("asset id cannot be changed")
            if asset.get("workspaceId") != current["workspace_id"]:
                raise ValidationError("asset workspaceId cannot be changed")
            self._validate_asset_links(
                conn,
                current["workspace_id"],
                asset_id,
                asset.get("links"),
                asset_classification=asset.get("classification"),
            )
            conn.execute(
                """
                UPDATE assets SET
                    name = %s, kind = %s, layer = %s, description = %s, owner = %s,
                    classification = %s, freshness_sla = %s,
                    schema_version = %s, contract = %s,
                    project_profile = %s, service_principal = %s,
                    configuration = %s, trust = %s,
                    version = version + 1, updated_at = now()
                WHERE id = %s
                """,
                (
                    asset["name"],
                    asset["kind"],
                    asset.get("layer"),
                    asset.get("description", ""),
                    asset["owner"],
                    asset["classification"],
                    asset["freshnessSla"],
                    asset["schemaVersion"],
                    asset["contract"],
                    asset["projectProfile"],
                    asset["servicePrincipal"],
                    _json(asset.get("configuration") or {}),
                    _json(asset.get("trust") or {}),
                    asset_id,
                ),
            )
            self._replace_links(conn, asset_id, asset.get("links"))
            row = conn.execute(
                "SELECT a.*, w.project_id FROM assets a "
                "JOIN workspaces w ON w.id = a.workspace_id WHERE a.id = %s",
                (asset_id,),
            ).fetchone()
            assert row is not None
            return self._asset_record(conn, row)

    # ------------------------------------------------------------------
    # Source connections and ingestion runs
    # ------------------------------------------------------------------
    @staticmethod
    def _source_connection_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "workspaceId": row["workspace_id"],
            "name": row["name"],
            "engine": row["engine"],
            "host": row["host"],
            "port": row["port"],
            "database": row["database_name"],
            "schema": row["schema_name"],
            "username": row["username"],
            "secretRef": row["secret_ref"],
            "status": row["status"],
            "validatedAt": _opt_iso(row.get("validated_at")),
            "lastError": row.get("last_error"),
            "discoveredTables": list(row.get("discovered_tables") or []),
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_source_connection(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        connection_id = new_id("src")
        now = utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM workspaces WHERE id = %s", (workspace_id,)
            ).fetchone() is None:
                raise NotFoundError(f"workspace {workspace_id!r} not found")
            try:
                row = conn.execute(
                    """
                    INSERT INTO source_connections (
                        id, workspace_id, name, engine, host, port,
                        database_name, schema_name, username, secret_ref,
                        created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        connection_id,
                        workspace_id,
                        data["name"],
                        data["engine"],
                        data["host"],
                        data["port"],
                        data["database"],
                        data["schema"],
                        data["username"],
                        data["secretRef"],
                        now,
                        now,
                    ),
                ).fetchone()
            except UniqueViolation as exc:
                raise ConflictError(
                    f"source connection {data['name']!r} already exists in workspace"
                ) from exc
            assert row is not None
            return self._source_connection_record(row)

    def get_source_connection(
        self, connection_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM source_connections WHERE id = %s",
                (connection_id,),
            ).fetchone()
            return self._source_connection_record(row) if row is not None else None

    def list_source_connections(
        self, workspace_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM source_connections WHERE workspace_id = %s "
                "ORDER BY created_at, id",
                (workspace_id,),
            ).fetchall()
            return [self._source_connection_record(row) for row in rows]

    def update_source_connection_validation(
        self,
        connection_id: str,
        *,
        status: str,
        validated_at: str | None = None,
        last_error: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE source_connections SET
                    status = %s, validated_at = %s, last_error = %s,
                    version = version + 1, updated_at = now()
                WHERE id = %s RETURNING *
                """,
                (status, validated_at, last_error, connection_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"source connection {connection_id!r} not found")
            return self._source_connection_record(row)

    def update_source_connection_tables(
        self,
        connection_id: str,
        discovered_tables: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE source_connections SET
                    discovered_tables = %s,
                    version = version + 1, updated_at = now()
                WHERE id = %s RETURNING *
                """,
                (_json(discovered_tables), connection_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"source connection {connection_id!r} not found")
            return self._source_connection_record(row)

    @staticmethod
    def _ingestion_run_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "workspaceId": row["workspace_id"],
            "assetId": row["asset_id"],
            "job": row["job"],
            "dagsterRunId": row.get("dagster_run_id"),
            "status": row["status"],
            "rationale": row.get("rationale", ""),
            "error": row.get("error"),
            "triggeredBy": row["triggered_by"],
            "version": row.get("version", 1),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_ingestion_run(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        run_id = new_id("ing")
        now = utc_now()
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO ingestion_runs (
                    id, workspace_id, asset_id, job, status, rationale,
                    triggered_by, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    run_id,
                    workspace_id,
                    data["assetId"],
                    data["job"],
                    data.get("status", "triggered"),
                    data.get("rationale", ""),
                    data["triggeredBy"],
                    now,
                    now,
                ),
            ).fetchone()
            assert row is not None
            return self._ingestion_run_record(row)

    def update_ingestion_run(
        self, run_id: str, **fields: Any
    ) -> dict[str, Any]:
        columns = {
            "dagsterRunId": "dagster_run_id",
            "status": "status",
            "error": "error",
            "rationale": "rationale",
        }
        assignments: list[str] = []
        values: list[Any] = []
        for key, value in fields.items():
            column = columns.get(key)
            if column is None:
                raise ValidationError(f"unknown ingestion run field {key!r}")
            assignments.append(f"{column} = %s")
            values.append(value)
        if not assignments:
            current = self.get_ingestion_run(run_id)
            if current is None:
                raise NotFoundError(f"ingestion run {run_id!r} not found")
            return current
        assignments.extend(["version = version + 1", "updated_at = now()"])
        values.append(run_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE ingestion_runs SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                tuple(values),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"ingestion run {run_id!r} not found")
            return self._ingestion_run_record(row)

    def get_ingestion_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ingestion_runs WHERE id = %s", (run_id,)
            ).fetchone()
            return self._ingestion_run_record(row) if row is not None else None

    def list_ingestion_runs(
        self, workspace_id: str, asset_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if asset_id is None:
                rows = conn.execute(
                    "SELECT * FROM ingestion_runs WHERE workspace_id = %s "
                    "ORDER BY created_at DESC, id DESC",
                    (workspace_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ingestion_runs WHERE workspace_id = %s "
                    "AND asset_id = %s ORDER BY created_at DESC, id DESC",
                    (workspace_id, asset_id),
                ).fetchall()
            return [self._ingestion_run_record(row) for row in rows]

    @staticmethod
    def _transformation_run_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "workspaceId": row["workspace_id"],
            "target": row["target"],
            "job": row["job"],
            "dagsterRunId": row.get("dagster_run_id"),
            "status": row["status"],
            "rationale": row.get("rationale", ""),
            "error": row.get("error"),
            "triggeredBy": row["triggered_by"],
            "version": row.get("version", 1),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_transformation_run(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        run_id = new_id("trf")
        now = utc_now()
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO transformation_runs (
                    id, workspace_id, target, job, status, rationale,
                    triggered_by, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    run_id,
                    workspace_id,
                    data["target"],
                    data["job"],
                    data.get("status", "triggered"),
                    data.get("rationale", ""),
                    data["triggeredBy"],
                    now,
                    now,
                ),
            ).fetchone()
            assert row is not None
            return self._transformation_run_record(row)

    def update_transformation_run(
        self, run_id: str, **fields: Any
    ) -> dict[str, Any]:
        columns = {
            "dagsterRunId": "dagster_run_id",
            "status": "status",
            "error": "error",
            "rationale": "rationale",
        }
        assignments: list[str] = []
        values: list[Any] = []
        for key, value in fields.items():
            column = columns.get(key)
            if column is None:
                raise ValidationError(f"unknown transformation run field {key!r}")
            assignments.append(f"{column} = %s")
            values.append(value)
        if not assignments:
            current = self.get_transformation_run(run_id)
            if current is None:
                raise NotFoundError(f"transformation run {run_id!r} not found")
            return current
        assignments.extend(["version = version + 1", "updated_at = now()"])
        values.append(run_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE transformation_runs SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                tuple(values),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"transformation run {run_id!r} not found")
            return self._transformation_run_record(row)

    def get_transformation_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM transformation_runs WHERE id = %s", (run_id,)
            ).fetchone()
            return self._transformation_run_record(row) if row is not None else None

    def list_transformation_runs(
        self, workspace_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM transformation_runs WHERE workspace_id = %s "
                "ORDER BY created_at DESC, id DESC",
                (workspace_id,),
            ).fetchall()
            return [self._transformation_run_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Trust snapshots
    # ------------------------------------------------------------------
    @staticmethod
    def _snapshot_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "assetId": row["asset_id"],
            "observedAt": _iso(row["observed_at"]),
            "sourceTimestamp": _opt_iso(row.get("source_timestamp")),
            "sourceSystem": row.get("source_system"),
            "lastSuccessfulRun": _opt_iso(row.get("last_successful_run")),
            "qualityStatus": row["quality_status"],
            "healthStatus": row["health_status"],
            "runtimeUpstream": list(row.get("runtime_upstream") or []),
            "checks": list(row.get("checks") or []),
            "metadata": row.get("metadata") or {},
            "createdAt": _iso(row["created_at"]),
        }

    def save_trust_snapshot(
        self, asset_id: str, snapshot: Mapping[str, Any]
    ) -> dict[str, Any]:
        snapshot = dict(snapshot)
        observed_at = snapshot.get("observedAt")
        if not isinstance(observed_at, str) or not observed_at:
            raise ValidationError("trust snapshot requires observedAt")
        quality = snapshot.get("qualityStatus", "unknown")
        if quality not in ("passing", "failing", "unknown"):
            raise ValidationError("invalid qualityStatus")
        health = snapshot.get("healthStatus", "unknown")
        if health not in ("healthy", "degraded", "unhealthy", "unknown"):
            raise ValidationError("invalid healthStatus")
        runtime_upstream = snapshot.get("runtimeUpstream") or []
        checks = snapshot.get("checks") or []
        if not isinstance(runtime_upstream, list) or not isinstance(checks, list):
            raise ValidationError("runtimeUpstream and checks must be arrays")
        snapshot_id = snapshot.get("id") or new_id("snap")
        now = utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM assets WHERE id = %s", (asset_id,)
            ).fetchone() is None:
                raise NotFoundError(f"asset {asset_id!r} not found")
            row = conn.execute(
                """
                INSERT INTO trust_snapshots (
                    id, asset_id, observed_at, source_timestamp, source_system,
                    last_successful_run, quality_status, health_status,
                    runtime_upstream, checks, metadata, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    snapshot_id,
                    asset_id,
                    observed_at,
                    snapshot.get("sourceTimestamp"),
                    snapshot.get("sourceSystem"),
                    snapshot.get("lastSuccessfulRun"),
                    quality,
                    health,
                    Jsonb(runtime_upstream),
                    Jsonb(checks),
                    _json(snapshot.get("metadata") or {}),
                    now,
                ),
            ).fetchone()
            assert row is not None
            return self._snapshot_record(row)

    def latest_trust_snapshot(self, asset_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM trust_snapshots WHERE asset_id = %s "
                "ORDER BY observed_at DESC, created_at DESC, id DESC LIMIT 1",
                (asset_id,),
            ).fetchone()
            return self._snapshot_record(row) if row is not None else None

    def list_trust_snapshots(self, asset_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM trust_snapshots WHERE asset_id = %s "
                "ORDER BY observed_at, created_at, id",
                (asset_id,),
            ).fetchall()
            return [self._snapshot_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Deployments and workflow correlation
    # ------------------------------------------------------------------
    @staticmethod
    def _deployment_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "workspaceId": row["workspace_id"],
            "action": row["action"],
            "status": row["status"],
            "initiator": row["initiator"],
            "initiatorKind": row.get("initiator_kind", "user"),
            "executedAs": row["executed_as"],
            "executedAsKind": row.get("executed_as_kind", "user"),
            "targetRevision": row.get("target_revision"),
            "rationale": row.get("rationale"),
            "planHash": row.get("plan_hash"),
            "summary": row.get("summary"),
            "sourceCommit": row.get("source_commit"),
            "sourceRepository": row.get("source_repository"),
            "sourceManifestPath": row.get("source_manifest_path"),
            "processInstanceId": row.get("process_instance_id"),
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_deployment(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        deployment_id = new_id("dep")
        now = utc_now()
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM workspaces WHERE id = %s", (workspace_id,)
            ).fetchone() is None:
                raise NotFoundError(f"workspace {workspace_id!r} not found")
            row = conn.execute(
                """
                INSERT INTO deployments (
                    id, workspace_id, action, status, initiator, initiator_kind,
                    executed_as, executed_as_kind, target_revision, rationale,
                    source_commit, source_repository, source_manifest_path,
                    created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    deployment_id,
                    workspace_id,
                    data["action"],
                    data.get("status", "queued"),
                    data.get("initiator", ""),
                    data.get("initiatorKind", "user"),
                    data.get("executedAs", data.get("initiator", "")),
                    data.get(
                        "executedAsKind",
                        data.get("initiatorKind", "user"),
                    ),
                    data.get("targetRevision"),
                    data.get("rationale"),
                    data.get("sourceCommit"),
                    data.get("sourceRepository"),
                    data.get("sourceManifestPath"),
                    now,
                    now,
                ),
            ).fetchone()
            assert row is not None
            return self._deployment_record(row)

    def get_deployment(self, deployment_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM deployments WHERE id = %s", (deployment_id,)
            ).fetchone()
            return self._deployment_record(row) if row is not None else None

    def list_deployments(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM deployments WHERE workspace_id = %s "
                "ORDER BY created_at DESC, id DESC",
                (workspace_id,),
            ).fetchall()
            return [self._deployment_record(row) for row in rows]

    def update_deployment(
        self, deployment_id: str, **fields: Any
    ) -> dict[str, Any]:
        column_map = {
            "status": "status",
            "processInstanceId": "process_instance_id",
            "planHash": "plan_hash",
            "summary": "summary",
            "sourceCommit": "source_commit",
            "sourceRepository": "source_repository",
            "sourceManifestPath": "source_manifest_path",
            "rationale": "rationale",
            "targetRevision": "target_revision",
            "executedAs": "executed_as",
            "executedAsKind": "executed_as_kind",
            "initiatorKind": "initiator_kind",
        }
        unknown = set(fields) - set(column_map)
        if unknown:
            raise ValueError(f"unknown deployment field(s): {', '.join(sorted(unknown))}")
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM deployments WHERE id = %s", (deployment_id,)
            ).fetchone()
            if existing is None:
                raise NotFoundError(f"deployment {deployment_id!r} not found")
            assignments = ["version = version + 1", "updated_at = now()"]
            params: list[Any] = []
            for key, value in fields.items():
                assignments.append(f"{column_map[key]} = %s")
                params.append(value)
            params.append(deployment_id)
            row = conn.execute(
                f"UPDATE deployments SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                params,
            ).fetchone()
            assert row is not None
            return self._deployment_record(row)

    @staticmethod
    def _workflow_definition_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "processKey": row["process_key"],
            "version": row["version"],
            "resourceName": row["resource_name"],
            "deploymentId": row["deployment_id"],
            "checksum": row["checksum"],
            "deployedBy": row["deployed_by"],
            "deployedAt": _iso(row["deployed_at"]),
        }

    def save_workflow_definition(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO workflow_definitions (
                    process_key, version, resource_name, deployment_id,
                    checksum, deployed_by, deployed_at
                ) VALUES (%s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (process_key, version) DO UPDATE SET
                    resource_name = EXCLUDED.resource_name,
                    deployment_id = EXCLUDED.deployment_id,
                    checksum = EXCLUDED.checksum,
                    deployed_by = EXCLUDED.deployed_by,
                    deployed_at = now()
                RETURNING *
                """,
                (
                    record["processKey"],
                    int(record["version"]),
                    record["resourceName"],
                    record["deploymentId"],
                    record["checksum"],
                    record.get("deployedBy", ""),
                ),
            ).fetchone()
            assert row is not None
            return self._workflow_definition_record(row)

    def list_workflow_definitions(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_definitions "
                "ORDER BY process_key, version"
            ).fetchall()
            return [self._workflow_definition_record(row) for row in rows]

    @staticmethod
    def _workflow_instance_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "processInstanceId": row["process_instance_id"],
            "processDefinitionKey": row["process_definition_key"],
            "processDefinitionVersion": row["process_definition_version"],
            "deploymentId": row.get("deployment_id"),
            "workspaceId": row.get("workspace_id"),
            "businessKey": row["business_key"],
            "status": row["status"],
            "metadata": row.get("metadata") or {},
            "startedAt": _iso(row["started_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def save_workflow_instance(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO workflow_instances (
                    process_instance_id, process_definition_key,
                    process_definition_version, deployment_id, workspace_id,
                    business_key, status, metadata, started_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now(), now())
                ON CONFLICT (process_instance_id) DO UPDATE SET
                    process_definition_key = EXCLUDED.process_definition_key,
                    process_definition_version = EXCLUDED.process_definition_version,
                    deployment_id = COALESCE(EXCLUDED.deployment_id, workflow_instances.deployment_id),
                    workspace_id = COALESCE(EXCLUDED.workspace_id, workflow_instances.workspace_id),
                    business_key = EXCLUDED.business_key,
                    status = EXCLUDED.status,
                    metadata = EXCLUDED.metadata,
                    updated_at = now()
                RETURNING *
                """,
                (
                    record["processInstanceId"],
                    record["processDefinitionKey"],
                    int(record["processDefinitionVersion"]),
                    record.get("deploymentId"),
                    record.get("workspaceId"),
                    record.get("businessKey", ""),
                    record.get("status", "running"),
                    _json(record.get("metadata") or {}),
                ),
            ).fetchone()
            assert row is not None
            return self._workflow_instance_record(row)

    def get_workflow_instance(
        self, process_instance_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflow_instances WHERE process_instance_id = %s",
                (process_instance_id,),
            ).fetchone()
            return (
                self._workflow_instance_record(row)
                if row is not None
                else None
            )

    def list_workflow_instances(
        self, deployment_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._connect() as conn:
            if deployment_id is None:
                rows = conn.execute(
                    "SELECT * FROM workflow_instances "
                    "ORDER BY started_at DESC, process_instance_id DESC LIMIT %s",
                    (bounded,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM workflow_instances WHERE deployment_id = %s "
                    "ORDER BY started_at DESC, process_instance_id DESC LIMIT %s",
                    (deployment_id, bounded),
                ).fetchall()
            return [self._workflow_instance_record(row) for row in rows]

    def update_workflow_instance(
        self, process_instance_id: str, **fields: Any
    ) -> dict[str, Any]:
        column_map = {
            "status": "status",
            "metadata": "metadata",
        }
        unknown = set(fields) - set(column_map)
        if unknown:
            raise ValueError(
                "unknown workflow instance field(s): "
                + ", ".join(sorted(unknown))
            )
        assignments = ["updated_at = now()"]
        params: list[Any] = []
        for key, value in fields.items():
            assignments.append(f"{column_map[key]} = %s")
            params.append(_json(value) if key == "metadata" else value)
        params.append(process_instance_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE workflow_instances SET {', '.join(assignments)} "
                "WHERE process_instance_id = %s RETURNING *",
                params,
            ).fetchone()
            if row is None:
                raise NotFoundError(
                    f"workflow instance {process_instance_id!r} not found"
                )
            return self._workflow_instance_record(row)

    # ------------------------------------------------------------------
    # Git connections, syncs and webhook deliveries
    # ------------------------------------------------------------------
    @staticmethod
    def _git_connection_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "provider": row["provider"],
            "repository": row["repository"],
            "manifestPath": row["manifest_path"],
            "credentialsRef": row.get("credentials_ref"),
            "defaultBranch": row.get("default_branch"),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_git_connection(self, data: Mapping[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO git_connections (
                    provider, repository, manifest_path, credentials_ref,
                    default_branch, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, now(), now())
                ON CONFLICT (provider, repository) DO UPDATE SET
                    manifest_path = EXCLUDED.manifest_path,
                    credentials_ref = EXCLUDED.credentials_ref,
                    default_branch = EXCLUDED.default_branch,
                    updated_at = now()
                RETURNING *
                """,
                (
                    data["provider"],
                    data["repository"],
                    data["manifestPath"],
                    data.get("credentialsRef"),
                    data.get("defaultBranch"),
                ),
            ).fetchone()
            assert row is not None
            return self._git_connection_record(row)

    def get_git_connection(
        self, provider: str, repository: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM git_connections WHERE provider = %s AND repository = %s",
                (provider, repository),
            ).fetchone()
            return self._git_connection_record(row) if row is not None else None

    def update_project_repository(
        self, project_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        with self._connect() as conn:
            connection = conn.execute(
                """
                INSERT INTO git_connections (
                    provider, repository, manifest_path, credentials_ref,
                    default_branch, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, now(), now())
                ON CONFLICT (provider, repository) DO UPDATE SET
                    manifest_path = EXCLUDED.manifest_path,
                    credentials_ref = COALESCE(EXCLUDED.credentials_ref, git_connections.credentials_ref),
                    default_branch = COALESCE(EXCLUDED.default_branch, git_connections.default_branch),
                    updated_at = now()
                RETURNING *
                """,
                (
                    data["provider"],
                    data["repository"],
                    data["manifestPath"],
                    data.get("credentialsRef"),
                    data.get("defaultBranch"),
                ),
            ).fetchone()
            assert connection is not None
            row = conn.execute(
                """
                UPDATE projects SET
                    source_provider = %s,
                    source_repository = %s,
                    source_manifest_path = %s,
                    source_default_branch = %s,
                    delivery_mode = %s,
                    version = version + 1,
                    updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (
                    data["provider"],
                    data["repository"],
                    data["manifestPath"],
                    data.get("defaultBranch") or "main",
                    data.get("deliveryMode") or "git-managed",
                    project_id,
                ),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"project {project_id!r} not found")
            return self._project_record(conn, row)

    @staticmethod
    def _project_proposal_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "projectId": row["project_id"],
            "provider": row["provider"],
            "repository": row["repository"],
            "branch": row["branch"],
            "baseBranch": row["base_branch"],
            "baseCommitSha": row["base_commit_sha"],
            "commitSha": row["commit_sha"],
            "manifestPath": row["manifest_path"],
            "title": row["title"],
            "body": row.get("body", ""),
            "pullRequestNumber": row.get("pull_request_number"),
            "pullRequestUrl": row.get("pull_request_url"),
            "pipelineStatus": row.get("pipeline_status", "unknown"),
            "drift": dict(row.get("drift") or {}),
            "createdBy": row["created_by"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_project_proposal(
        self, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        proposal_id = new_id("prop")
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO project_proposals (
                    id, project_id, provider, repository, branch, base_branch,
                    base_commit_sha, commit_sha, manifest_path, title, body,
                    pull_request_number, pull_request_url, pipeline_status,
                    drift, created_by, created_at, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, now(), now()
                ) RETURNING *
                """,
                (
                    proposal_id,
                    data["projectId"],
                    data["provider"],
                    data["repository"],
                    data["branch"],
                    data["baseBranch"],
                    data["baseCommitSha"],
                    data["commitSha"],
                    data["manifestPath"],
                    data["title"],
                    data.get("body", ""),
                    data.get("pullRequestNumber"),
                    data.get("pullRequestUrl"),
                    data.get("pipelineStatus", "unknown"),
                    _json(dict(data.get("drift") or {})),
                    data["createdBy"],
                ),
            ).fetchone()
            assert row is not None
            return self._project_proposal_record(row)

    def get_project_proposal(
        self, proposal_id: str, project_id: str | None = None
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if project_id is None:
                row = conn.execute(
                    "SELECT * FROM project_proposals WHERE id = %s",
                    (proposal_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM project_proposals WHERE id = %s AND project_id = %s",
                    (proposal_id, project_id),
                ).fetchone()
            return self._project_proposal_record(row) if row is not None else None

    def list_project_proposals(
        self, project_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM project_proposals WHERE project_id = %s "
                "ORDER BY created_at DESC, id DESC",
                (project_id,),
            ).fetchall()
            return [self._project_proposal_record(row) for row in rows]

    def update_project_proposal(
        self, proposal_id: str, **fields: Any
    ) -> dict[str, Any]:
        mapping = {
            "pipelineStatus": ("pipeline_status", False),
            "drift": ("drift", True),
            "commitSha": ("commit_sha", False),
        }
        assignments: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in mapping:
                continue
            column, is_json = mapping[key]
            assignments.append(f"{column} = %s")
            params.append(Jsonb(dict(value)) if is_json else value)
        assignments.append("updated_at = now()")
        params.append(proposal_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE project_proposals SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                params,
            ).fetchone()
            if row is None:
                raise NotFoundError(f"proposal {proposal_id!r} not found")
            return self._project_proposal_record(row)

    @staticmethod
    def _project_version_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "projectId": row["project_id"],
            "version": row["version"],
            "desiredState": dict(row.get("desired_state") or {}),
            "sha256": row["sha256"],
            "sourceEnvironment": row.get("source_environment"),
            "createdBy": row["created_by"],
            "createdAt": _iso(row["created_at"]),
        }

    def create_project_version(
        self,
        project_id: str,
        *,
        desired_state: Mapping[str, Any],
        sha256: str,
        source_environment: str | None,
        created_by: str,
    ) -> dict[str, Any]:
        version_id = new_id("pver")
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM projects WHERE id = %s", (project_id,)
            ).fetchone() is None:
                raise NotFoundError(f"project {project_id!r} not found")
            row = conn.execute(
                "SELECT coalesce(max(sequence), 0) AS max_seq "
                "FROM project_versions WHERE project_id = %s",
                (project_id,),
            ).fetchone()
            sequence = int(row["max_seq"]) + 1 if row else 1
            version = f"v{sequence}"
            inserted = conn.execute(
                """
                INSERT INTO project_versions (
                    id, project_id, version, sequence, desired_state,
                    sha256, source_environment, created_by, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
                RETURNING *
                """,
                (
                    version_id,
                    project_id,
                    version,
                    sequence,
                    Jsonb(dict(desired_state)),
                    sha256,
                    source_environment,
                    created_by,
                ),
            ).fetchone()
            assert inserted is not None
            return self._project_version_record(inserted)

    def get_project_version(
        self, project_id: str, version: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM project_versions WHERE project_id = %s AND version = %s",
                (project_id, version),
            ).fetchone()
            return self._project_version_record(row) if row is not None else None

    def list_project_versions(
        self, project_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM project_versions WHERE project_id = %s "
                "ORDER BY sequence DESC",
                (project_id,),
            ).fetchall()
            return [self._project_version_record(row) for row in rows]

    @staticmethod
    def _project_promotion_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "projectId": row["project_id"],
            "version": row.get("version"),
            "environment": row["environment"],
            "sourceEnvironment": row.get("source_environment"),
            "action": row["action"],
            "status": row["status"],
            "rationale": row["rationale"],
            "diff": dict(row.get("diff") or {}),
            "platformDeploymentId": row.get("platform_deployment_id"),
            "planHash": row.get("plan_hash"),
            "requestedBy": row["requested_by"],
            "approvedBy": row.get("approved_by"),
            "result": dict(row.get("result") or {}),
            "error": row.get("error"),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_project_promotion(
        self, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        promotion_id = new_id("promo")
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO project_promotions (
                    id, project_id, version, environment, source_environment,
                    action, status, rationale, diff, requested_by,
                    created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, 'pending_approval', %s, %s, %s, now(), now())
                RETURNING *
                """,
                (
                    promotion_id,
                    data["projectId"],
                    data.get("version"),
                    data["environment"],
                    data.get("sourceEnvironment"),
                    data["action"],
                    data["rationale"],
                    _json(dict(data.get("diff") or {})),
                    data["requestedBy"],
                ),
            ).fetchone()
            assert row is not None
            return self._project_promotion_record(row)

    def get_project_promotion(
        self, promotion_id: str, project_id: str | None = None
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if project_id is None:
                row = conn.execute(
                    "SELECT * FROM project_promotions WHERE id = %s",
                    (promotion_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM project_promotions WHERE id = %s AND project_id = %s",
                    (promotion_id, project_id),
                ).fetchone()
            return self._project_promotion_record(row) if row is not None else None

    def list_project_promotions(
        self, project_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM project_promotions WHERE project_id = %s "
                "ORDER BY created_at DESC, id DESC",
                (project_id,),
            ).fetchall()
            return [self._project_promotion_record(row) for row in rows]

    def update_project_promotion(
        self, promotion_id: str, **fields: Any
    ) -> dict[str, Any]:
        mapping = {
            "status": ("status", False),
            "approvedBy": ("approved_by", False),
            "platformDeploymentId": ("platform_deployment_id", False),
            "planHash": ("plan_hash", False),
            "result": ("result", True),
            "error": ("error", False),
        }
        assignments: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in mapping:
                continue
            column, is_json = mapping[key]
            assignments.append(f"{column} = %s")
            params.append(Jsonb(dict(value)) if is_json and isinstance(value, Mapping) else value)
        assignments.append("updated_at = now()")
        params.append(promotion_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE project_promotions SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                params,
            ).fetchone()
            if row is None:
                raise NotFoundError(f"promotion {promotion_id!r} not found")
            return self._project_promotion_record(row)

    @staticmethod
    def _git_sync_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "projectId": row.get("project_id"),
            "provider": row["provider"],
            "repository": row["repository"],
            "ref": row.get("ref", ""),
            "commitSha": row.get("commit_sha", ""),
            "manifestPath": row["manifest_path"],
            "action": row["action"],
            "status": row["status"],
            "deploymentId": row.get("deployment_id"),
            "requestedBy": row.get("requested_by"),
            "rationale": row.get("rationale"),
            "error": row.get("error"),
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_git_sync(self, data: Mapping[str, Any]) -> dict[str, Any]:
        sync_id = data.get("id") or new_id("sync")
        now = utc_now()
        with self._connect() as conn:
            try:
                row = conn.execute(
                    """
                    INSERT INTO git_syncs (
                        id, project_id, provider, repository, ref, commit_sha,
                        manifest_path, action, status, deployment_id,
                        requested_by, rationale, error, created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    RETURNING *
                    """,
                    (
                        sync_id,
                        data.get("projectId"),
                        data["provider"],
                        data["repository"],
                        data.get("ref", ""),
                        data.get("commitSha", ""),
                        data["manifestPath"],
                        data.get("action", "sync"),
                        data.get("status", "queued"),
                        data.get("deploymentId"),
                        data.get("requestedBy"),
                        data.get("rationale"),
                        data.get("error"),
                        now,
                        now,
                    ),
                ).fetchone()
            except ForeignKeyViolation as exc:
                raise NotFoundError(
                    f"project {data.get('projectId')!r} not found"
                ) from exc
            assert row is not None
            return self._git_sync_record(row)

    def get_git_sync(self, sync_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM git_syncs WHERE id = %s", (sync_id,)
            ).fetchone()
            return self._git_sync_record(row) if row is not None else None

    def update_git_sync(self, sync_id: str, **fields: Any) -> dict[str, Any]:
        column_map = {
            "status": "status",
            "projectId": "project_id",
            "deploymentId": "deployment_id",
            "commitSha": "commit_sha",
            "error": "error",
            "action": "action",
        }
        unknown = set(fields) - set(column_map)
        if unknown:
            raise ValueError(f"unknown git sync field(s): {', '.join(sorted(unknown))}")
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM git_syncs WHERE id = %s", (sync_id,)
            ).fetchone()
            if existing is None:
                raise NotFoundError(f"git sync {sync_id!r} not found")
            assignments = ["version = version + 1", "updated_at = now()"]
            params: list[Any] = []
            for key, value in fields.items():
                assignments.append(f"{column_map[key]} = %s")
                params.append(value)
            params.append(sync_id)
            try:
                row = conn.execute(
                    f"UPDATE git_syncs SET {', '.join(assignments)} "
                    "WHERE id = %s RETURNING *",
                    params,
                ).fetchone()
            except ForeignKeyViolation as exc:
                raise NotFoundError(
                    f"project {fields.get('projectId')!r} not found"
                ) from exc
            assert row is not None
            return self._git_sync_record(row)

    def record_webhook_delivery(
        self,
        provider: str,
        delivery_id: str,
        *,
        event_type: str,
        payload_sha256: str,
        status: str,
        sync_id: str | None = None,
    ) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO git_webhook_deliveries (
                    provider, delivery_id, event_type, payload_sha256,
                    received_at, status, sync_id
                ) VALUES (%s, %s, %s, %s, now(), %s, %s)
                ON CONFLICT (provider, delivery_id) DO NOTHING
                RETURNING provider
                """,
                (
                    provider,
                    delivery_id,
                    event_type,
                    payload_sha256,
                    status,
                    sync_id,
                ),
            ).fetchone()
            return row is not None

    def get_webhook_delivery(
        self, provider: str, delivery_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM git_webhook_deliveries "
                "WHERE provider = %s AND delivery_id = %s",
                (provider, delivery_id),
            ).fetchone()
            if row is None:
                return None
            return {
                "provider": row["provider"],
                "deliveryId": row["delivery_id"],
                "eventType": row["event_type"],
                "payloadSha256": row["payload_sha256"],
                "receivedAt": _iso(row["received_at"]),
                "status": row["status"],
                "syncId": row.get("sync_id"),
            }

    # ------------------------------------------------------------------
    # Durable deployment jobs, plans, actions and approvals
    # ------------------------------------------------------------------
    @staticmethod
    def _deployment_job_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "deploymentId": row["deployment_id"],
            "workspaceId": row["workspace_id"],
            "action": row["action"],
            "status": row["status"],
            "leaseOwner": row.get("lease_owner"),
            "leaseExpiresAt": _opt_iso(row.get("lease_expires_at")),
            "attempts": row["attempts"],
            "maxAttempts": row["max_attempts"],
            "payload": row.get("payload") or {},
            "result": row.get("result") or {},
            "error": row.get("error"),
            "startedAt": _opt_iso(row.get("started_at")),
            "finishedAt": _opt_iso(row.get("finished_at")),
            "version": row["version"],
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def create_deployment_job(
        self,
        deployment_id: str,
        workspace_id: str,
        action: str,
        *,
        status: str = "queued",
        max_attempts: int = 3,
        payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        job_id = new_id("job")
        with self._connect() as conn:
            try:
                row = conn.execute(
                    """
                    INSERT INTO deployment_jobs (
                        id, deployment_id, workspace_id, action, status,
                        max_attempts, payload, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, now(), now())
                    RETURNING *
                    """,
                    (
                        job_id,
                        deployment_id,
                        workspace_id,
                        action,
                        status,
                        max_attempts,
                        _json(dict(payload or {})),
                    ),
                ).fetchone()
            except UniqueViolation as exc:
                raise ConflictError(
                    f"deployment {deployment_id!r} already has a {action} job"
                ) from exc
            except ForeignKeyViolation as exc:
                raise NotFoundError("deployment or workspace not found") from exc
            assert row is not None
            return self._deployment_job_record(row)

    def get_deployment_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM deployment_jobs WHERE id = %s", (job_id,)
            ).fetchone()
            return self._deployment_job_record(row) if row is not None else None

    def list_deployment_jobs(
        self, deployment_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if deployment_id is None:
                rows = conn.execute(
                    "SELECT * FROM deployment_jobs ORDER BY created_at, id"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM deployment_jobs WHERE deployment_id = %s "
                    "ORDER BY created_at, id",
                    (deployment_id,),
                ).fetchall()
            return [self._deployment_job_record(row) for row in rows]

    def claim_next_deployment_job(
        self, worker_id: str, lease_seconds: int = 60
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                WITH candidate AS (
                    SELECT id FROM deployment_jobs
                    WHERE status IN ('queued', 'retrying', 'leased', 'running')
                      AND (lease_expires_at IS NULL OR lease_expires_at <= now())
                    ORDER BY created_at, id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                UPDATE deployment_jobs j SET
                    status = 'leased',
                    lease_owner = %s,
                    lease_expires_at = now() + (%s * interval '1 second'),
                    attempts = attempts + 1,
                    started_at = COALESCE(started_at, now()),
                    version = version + 1,
                    updated_at = now()
                FROM candidate
                WHERE j.id = candidate.id
                RETURNING j.*
                """,
                (worker_id, lease_seconds),
            ).fetchone()
            return self._deployment_job_record(row) if row is not None else None

    def claim_deployment_job(
        self,
        deployment_id: str,
        worker_id: str,
        *,
        action: str | None = None,
        lease_seconds: int = 60,
    ) -> dict[str, Any] | None:
        action_clause = " AND action = %s" if action is not None else ""
        params: list[Any] = [deployment_id]
        if action is not None:
            params.append(action)
        params.extend([worker_id, lease_seconds])
        sql = f"""
            WITH candidate AS (
                SELECT id FROM deployment_jobs
                WHERE deployment_id = %s
                  {action_clause}
                  AND status IN ('queued', 'retrying', 'leased', 'running')
                  AND (lease_expires_at IS NULL OR lease_expires_at <= now())
                ORDER BY created_at, id
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            UPDATE deployment_jobs j SET
                status = 'leased',
                lease_owner = %s,
                lease_expires_at = now() + (%s * interval '1 second'),
                attempts = attempts + 1,
                started_at = COALESCE(started_at, now()),
                version = version + 1,
                updated_at = now()
            FROM candidate
            WHERE j.id = candidate.id
            RETURNING j.*
        """
        with self._connect() as conn:
            row = conn.execute(sql, params).fetchone()
            return self._deployment_job_record(row) if row is not None else None

    def update_deployment_job(
        self, job_id: str, **fields: Any
    ) -> dict[str, Any]:
        column_map = {
            "status": "status",
            "leaseOwner": "lease_owner",
            "leaseExpiresAt": "lease_expires_at",
            "result": "result",
            "error": "error",
            "finishedAt": "finished_at",
        }
        unknown = set(fields) - set(column_map)
        if unknown:
            raise ValueError(
                f"unknown deployment job field(s): {', '.join(sorted(unknown))}"
            )
        assignments = ["version = version + 1", "updated_at = now()"]
        params: list[Any] = []
        for key, value in fields.items():
            assignments.append(f"{column_map[key]} = %s")
            if key == "result":
                params.append(_json(value or {}))
            else:
                params.append(value)
        params.append(job_id)
        with self._connect() as conn:
            row = conn.execute(
                f"UPDATE deployment_jobs SET {', '.join(assignments)} "
                "WHERE id = %s RETURNING *",
                params,
            ).fetchone()
            if row is None:
                raise NotFoundError(f"deployment job {job_id!r} not found")
            return self._deployment_job_record(row)

    def release_deployment_job(
        self, deployment_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE deployment_jobs SET
                    status = 'queued',
                    version = version + 1,
                    updated_at = now()
                WHERE deployment_id = %s AND status = 'awaiting_approval'
                RETURNING *
                """,
                (deployment_id,),
            ).fetchone()
            return self._deployment_job_record(row) if row is not None else None

    def fail_deployment_jobs(
        self, deployment_id: str, error: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                UPDATE deployment_jobs SET
                    status = 'failed',
                    error = %s,
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    finished_at = now(),
                    version = version + 1,
                    updated_at = now()
                WHERE deployment_id = %s
                  AND status IN ('awaiting_approval', 'queued', 'retrying',
                                 'leased', 'running')
                RETURNING *
                """,
                (error, deployment_id),
            ).fetchall()
            return [self._deployment_job_record(row) for row in rows]

    @staticmethod
    def _deployment_plan_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "deploymentId": row["deployment_id"],
            "workspaceId": row["workspace_id"],
            "planHash": row["plan_hash"],
            "steps": list(row.get("steps") or []),
            "gateResult": row.get("gate_result") or {},
            "summary": row.get("summary"),
            "deploymentTargetId": row.get("deployment_target_id"),
            "createdAt": _iso(row["created_at"]),
            "updatedAt": _iso(row["updated_at"]),
        }

    def save_deployment_plan(
        self,
        deployment_id: str,
        workspace_id: str,
        plan: Mapping[str, Any],
    ) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO deployment_plans (
                    deployment_id, workspace_id, plan_hash, steps,
                    gate_result, summary, deployment_target_id, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, now(), now())
                ON CONFLICT (deployment_id) DO UPDATE SET
                    workspace_id = EXCLUDED.workspace_id,
                    plan_hash = EXCLUDED.plan_hash,
                    steps = EXCLUDED.steps,
                    gate_result = EXCLUDED.gate_result,
                    summary = EXCLUDED.summary,
                    deployment_target_id = EXCLUDED.deployment_target_id,
                    updated_at = now()
                RETURNING *
                """,
                (
                    deployment_id,
                    workspace_id,
                    plan["planHash"],
                    Jsonb(list(plan.get("steps") or [])),
                    _json(dict(plan.get("gateResult") or {})),
                    plan.get("summary"),
                    plan.get("deploymentTargetId"),
                ),
            ).fetchone()
            assert row is not None
            return self._deployment_plan_record(row)

    def get_deployment_plan(
        self, deployment_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM deployment_plans WHERE deployment_id = %s",
                (deployment_id,),
            ).fetchone()
            return self._deployment_plan_record(row) if row is not None else None

    @staticmethod
    def _deployment_action_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "deploymentId": row["deployment_id"],
            "stepId": row["step_id"],
            "assetId": row["asset_id"],
            "operation": row["operation"],
            "status": row["status"],
            "beforeState": row.get("before_state"),
            "afterState": row.get("after_state"),
            "executedAs": row["executed_as"],
            "error": row.get("error"),
            "createdAt": _iso(row["created_at"]),
        }

    @staticmethod
    def _json_or_none(value: Any) -> Any:
        if value is None:
            return None
        return Jsonb(value)

    def record_deployment_action(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]:
        action_id = record.get("id") or new_id("act")
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO deployment_actions (
                    id, deployment_id, step_id, asset_id, operation, status,
                    before_state, after_state, executed_as, error, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                RETURNING *
                """,
                (
                    action_id,
                    record["deploymentId"],
                    record["stepId"],
                    record["assetId"],
                    record["operation"],
                    record.get("status", "succeeded"),
                    self._json_or_none(record.get("beforeState")),
                    self._json_or_none(record.get("afterState")),
                    record.get("executedAs", ""),
                    record.get("error"),
                ),
            ).fetchone()
            assert row is not None
            return self._deployment_action_record(row)

    def list_deployment_actions(
        self, deployment_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM deployment_actions WHERE deployment_id = %s "
                "ORDER BY created_at, id",
                (deployment_id,),
            ).fetchall()
            return [self._deployment_action_record(row) for row in rows]

    def latest_applied_deployment(
        self,
        workspace_id: str,
        *,
        exclude_deployment_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if exclude_deployment_id:
                row = conn.execute(
                    "SELECT * FROM deployments WHERE workspace_id = %s "
                    "AND status = 'applied' AND id <> %s "
                    "ORDER BY updated_at DESC, created_at DESC LIMIT 1",
                    (workspace_id, exclude_deployment_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM deployments WHERE workspace_id = %s "
                    "AND status = 'applied' "
                    "ORDER BY updated_at DESC, created_at DESC LIMIT 1",
                    (workspace_id,),
                ).fetchone()
            return self._deployment_record(row) if row is not None else None

    @staticmethod
    def _deployment_approval_record(row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "deploymentId": row["deployment_id"],
            "taskId": row["task_id"],
            "approverSubject": row["approver_subject"],
            "decision": row["decision"],
            "rationale": row.get("rationale"),
            "processInstanceId": row.get("process_instance_id"),
            "processDefinitionKey": row.get("process_definition_key"),
            "processDefinitionVersion": row.get("process_definition_version"),
            "planHash": row.get("plan_hash"),
            "createdAt": _iso(row["created_at"]),
        }

    def save_deployment_approval(
        self, record: Mapping[str, Any]
    ) -> dict[str, Any]:
        approval_id = record.get("id") or new_id("apr")
        with self._connect() as conn:
            row = conn.execute(
                """
                INSERT INTO deployment_approvals (
                    id, deployment_id, task_id, approver_subject, decision,
                    rationale, process_instance_id, process_definition_key,
                    process_definition_version, plan_hash, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                RETURNING *
                """,
                (
                    approval_id,
                    record["deploymentId"],
                    record["taskId"],
                    record["approverSubject"],
                    record["decision"],
                    record.get("rationale"),
                    record.get("processInstanceId"),
                    record.get("processDefinitionKey"),
                    record.get("processDefinitionVersion"),
                    record.get("planHash"),
                ),
            ).fetchone()
            assert row is not None
            return self._deployment_approval_record(row)

    def get_deployment_approvals(
        self, deployment_id: str
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM deployment_approvals WHERE deployment_id = %s "
                "ORDER BY created_at, id",
                (deployment_id,),
            ).fetchall()
            return [self._deployment_approval_record(row) for row in rows]

    def get_service_principal(
        self, name: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM service_principals WHERE name = %s", (name,)
            ).fetchone()
            if row is None:
                return None
            return {
                "name": row["name"],
                "projectId": row["project_id"],
                "purpose": row["purpose"],
                "projectProfile": row["project_profile"],
                "version": row["version"],
                "createdAt": _iso(row["created_at"]),
                "updatedAt": _iso(row["updated_at"]),
            }

    # ------------------------------------------------------------------
    # Manifest import and profile registry snapshot
    # ------------------------------------------------------------------
    def apply_manifest(
        self,
        manifest: Mapping[str, Any],
        provenance: Mapping[str, Any],
    ) -> dict[str, Any]:
        metadata = manifest["metadata"]
        spec = manifest["spec"]
        now = utc_now()
        provider = provenance.get("provider")
        repository = provenance.get("repository")
        manifest_path = provenance.get("manifestPath")
        commit_sha = provenance.get("commitSha")
        with self._connect() as conn:
            project_row = conn.execute(
                "SELECT * FROM projects WHERE name = %s",
                (metadata["name"],),
            ).fetchone()
            if project_row is None:
                project_id = new_id("proj")
                conn.execute(
                    """
                    INSERT INTO projects (
                        id, name, owner, description, project_profile,
                        source_provider, source_repository, source_manifest_path,
                        last_synced_commit, delivery_mode, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        project_id,
                        metadata["name"],
                        metadata["owner"],
                        metadata.get("description", ""),
                        spec["projectProfile"],
                        provider,
                        repository,
                        manifest_path,
                        commit_sha,
                        str(spec.get("deliveryMode") or "ui-managed"),
                        now,
                        now,
                    ),
                )
            else:
                project_id = project_row["id"]
                conn.execute(
                    """
                    UPDATE projects SET
                        owner = %s, description = %s, project_profile = %s,
                        source_provider = %s, source_repository = %s,
                        source_manifest_path = %s, last_synced_commit = %s,
                        version = version + 1, updated_at = now()
                    WHERE id = %s
                    """,
                    (
                        metadata["owner"],
                        metadata.get("description", ""),
                        spec["projectProfile"],
                        provider,
                        repository,
                        manifest_path,
                        commit_sha,
                        project_id,
                    ),
                )

            for principal in spec.get("servicePrincipals") or []:
                existing_principal = conn.execute(
                    "SELECT * FROM service_principals WHERE name = %s FOR UPDATE",
                    (principal["name"],),
                ).fetchone()
                if existing_principal is None:
                    conn.execute(
                        """
                        INSERT INTO service_principals (
                            name, project_id, purpose, project_profile,
                            created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            principal["name"],
                            project_id,
                            principal["purpose"],
                            principal["projectProfile"],
                            now,
                            now,
                        ),
                    )
                elif existing_principal["project_id"] != project_id:
                    raise ConflictError(
                        f"service principal {principal['name']!r} is bound to another project"
                    )
                else:
                    conn.execute(
                        """
                        UPDATE service_principals SET
                            purpose = %s, project_profile = %s,
                            version = version + 1, updated_at = now()
                        WHERE name = %s
                        """,
                        (
                            principal["purpose"],
                            principal["projectProfile"],
                            principal["name"],
                        ),
                    )

            workspace_ids: dict[str, str] = {}
            for workspace in spec.get("workspaces") or []:
                target = workspace.get("deploymentTarget")
                if target:
                    conn.execute(
                        """
                        INSERT INTO deployment_targets (
                            id, name, kind, logical, created_at
                        ) VALUES (%s, %s, 'logical', true, now())
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (target, target),
                    )
                existing_ws = conn.execute(
                    "SELECT * FROM workspaces WHERE project_id = %s AND name = %s",
                    (project_id, workspace["name"]),
                ).fetchone()
                if existing_ws is None:
                    workspace_id = new_id("ws")
                    conn.execute(
                        """
                        INSERT INTO workspaces (
                            id, project_id, name, environment,
                            logical_isolation, deployment_target_id,
                            created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, true, %s, %s, %s)
                        """,
                        (
                            workspace_id,
                            project_id,
                            workspace["name"],
                            workspace["environment"],
                            target,
                            now,
                            now,
                        ),
                    )
                else:
                    workspace_id = existing_ws["id"]
                    conn.execute(
                        """
                        UPDATE workspaces SET
                            environment = %s, logical_isolation = true,
                            deployment_target_id = %s,
                            version = version + 1, updated_at = now()
                        WHERE id = %s
                        """,
                        (
                            workspace["environment"],
                            target,
                            workspace_id,
                        ),
                    )
                workspace_ids[workspace["name"]] = workspace_id

            asset_ids: list[str] = []
            for workspace in spec.get("workspaces") or []:
                workspace_id = workspace_ids[workspace["name"]]
                for asset in workspace.get("assets") or []:
                    if asset.get("workspaceId") != workspace["name"]:
                        raise ValidationError(
                            "asset workspaceId does not match manifest workspace",
                            details=[
                                {
                                    "path": "workspaceId",
                                    "message": "asset workspaceId must equal enclosing workspace name",
                                }
                            ],
                        )
                    asset_id = asset["id"]
                    existing_asset = conn.execute(
                        "SELECT * FROM assets WHERE id = %s FOR UPDATE",
                        (asset_id,),
                    ).fetchone()
                    if existing_asset is None:
                        try:
                            conn.execute(
                                """
                                INSERT INTO assets (
                                    id, workspace_id, name, kind, layer, description, owner,
                                    classification, freshness_sla, schema_version,
                                    contract, project_profile, service_principal,
                                    configuration, trust, source_provider,
                                    source_repository, source_manifest_path,
                                    source_commit_sha, created_at, updated_at
                                ) VALUES (
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                                )
                                """,
                                (
                                    asset_id,
                                    workspace_id,
                                    asset["name"],
                                    asset["kind"],
                                    asset.get("layer"),
                                    asset.get("description", ""),
                                    asset["owner"],
                                    asset["classification"],
                                    asset["freshnessSla"],
                                    asset["schemaVersion"],
                                    asset["contract"],
                                    asset["projectProfile"],
                                    asset["servicePrincipal"],
                                    _json(asset.get("configuration") or {}),
                                    _json(asset.get("trust") or {}),
                                    provider,
                                    repository,
                                    manifest_path,
                                    commit_sha,
                                    now,
                                    now,
                                ),
                            )
                        except UniqueViolation as exc:
                            raise ConflictError(
                                f"asset id {asset_id!r} already exists"
                            ) from exc
                    elif existing_asset["workspace_id"] != workspace_id:
                        raise ConflictError(
                            f"asset id {asset_id!r} is bound to another workspace"
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE assets SET
                                name = %s, kind = %s, layer = %s, description = %s, owner = %s,
                                classification = %s, freshness_sla = %s,
                                schema_version = %s, contract = %s,
                                project_profile = %s, service_principal = %s,
                                configuration = %s, trust = %s,
                                source_provider = %s, source_repository = %s,
                                source_manifest_path = %s, source_commit_sha = %s,
                                version = version + 1, updated_at = now()
                            WHERE id = %s
                            """,
                            (
                                asset["name"],
                                asset["kind"],
                                asset.get("layer"),
                                asset.get("description", ""),
                                asset["owner"],
                                asset["classification"],
                                asset["freshnessSla"],
                                asset["schemaVersion"],
                                asset["contract"],
                                asset["projectProfile"],
                                asset["servicePrincipal"],
                                _json(asset.get("configuration") or {}),
                                _json(asset.get("trust") or {}),
                                provider,
                                repository,
                                manifest_path,
                                commit_sha,
                                asset_id,
                            ),
                        )
                    asset_ids.append(asset_id)

            for workspace in spec.get("workspaces") or []:
                workspace_id = workspace_ids[workspace["name"]]
                for asset in workspace.get("assets") or []:
                    asset_id = asset["id"]
                    for link_index, link in enumerate(asset.get("links") or []):
                        target = link["targetAssetId"]
                        target_row = conn.execute(
                            "SELECT workspace_id FROM assets WHERE id = %s",
                            (target,),
                        ).fetchone()
                        if (
                            target_row is None
                            or target_row["workspace_id"] != workspace_id
                            or target == asset_id
                        ):
                            raise ValidationError(
                                f"invalid asset link target {target!r}",
                                details=[
                                    {
                                        "path": f"links[{link_index}].targetAssetId",
                                        "message": f"link target {target!r} is not valid in workspace",
                                    }
                                ],
                            )
                    self._replace_links(conn, asset_id, asset.get("links"))

            return {
                "projectId": project_id,
                "workspaceIds": [
                    workspace_ids[workspace["name"]]
                    for workspace in spec.get("workspaces") or []
                ],
                "assetIds": asset_ids,
            }

    def sync_profile_registry(self, registry: Any) -> None:
        version = str(getattr(registry, "version"))
        profiles = getattr(registry, "profiles")
        bindings = getattr(registry, "group_bindings")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO profile_registries (version, applied_at) "
                "VALUES (%s, now()) ON CONFLICT (version) DO UPDATE SET applied_at = now()",
                (version,),
            )
            for profile in profiles.values():
                conn.execute(
                    """
                    INSERT INTO project_profiles (
                        name, version, description, permissions
                    ) VALUES (%s, %s, %s, %s)
                    ON CONFLICT (name, version) DO UPDATE SET
                        description = EXCLUDED.description,
                        permissions = EXCLUDED.permissions
                    """,
                    (
                        profile.name,
                        profile.version,
                        profile.description,
                        Jsonb(sorted(profile.permissions)),
                    ),
                )
            conn.execute(
                "DELETE FROM security_group_bindings WHERE registry_version = %s",
                (version,),
            )
            for group_name, profile_names in bindings.items():
                for profile_name in profile_names:
                    profile = profiles[profile_name]
                    conn.execute(
                        """
                        INSERT INTO security_group_bindings (
                            registry_version, group_name, profile_name,
                            profile_version
                        ) VALUES (%s, %s, %s, %s)
                        ON CONFLICT DO NOTHING
                        """,
                        (version, group_name, profile_name, profile.version),
                    )
