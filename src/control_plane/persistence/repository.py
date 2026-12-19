"""PostgreSQL repository for the control-plane metadata store.

# @arch-id: SYS-CONTROL-PLANE.CNT-DB
# @arch-id: SYS-CONTROL-PLANE.CNT-DB.CMP-SCHEMA
# @arch-rel: REL-API-DB-01
# @arch-rel: REL-API-DB-02
# @arch-rel: REL-API-DB-03
# @arch-rel: REL-API-DB-04
# @arch-rel: REL-API-DB-05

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

    def apply_manifest(
        self,
        manifest: Mapping[str, Any],
        provenance: Mapping[str, Any],
    ) -> dict[str, Any]: ...
    def sync_profile_registry(self, registry: Any) -> None: ...


class PostgresRepository:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self.dsn, row_factory=dict_row)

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
        source_fields = {
            "provider": row.get("source_provider"),
            "repository": row.get("source_repository"),
            "manifestPath": row.get("source_manifest_path"),
            "defaultBranch": row.get("source_default_branch"),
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
                        created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        project_id,
                        data["name"],
                        data["owner"],
                        data.get("description", ""),
                        data["projectProfile"],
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

    def _validate_asset_links(
        self,
        conn: psycopg.Connection[Any],
        workspace_id: str,
        asset_id: str,
        links: Any,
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
                "SELECT workspace_id FROM assets WHERE id = %s", (target,)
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
                raise ValidationError(
                    f"link target {target!r} is in another workspace",
                    details=[
                        {
                            "path": f"links[{index}].targetAssetId",
                            "message": f"link target {target!r} is not in workspace",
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
                conn, workspace_id, str(asset["id"]), asset.get("links")
            )
            try:
                conn.execute(
                    """
                    INSERT INTO assets (
                        id, workspace_id, name, kind, description, owner,
                        classification, freshness_sla, schema_version, contract,
                        project_profile, service_principal, configuration, trust,
                        source_provider, source_repository, source_manifest_path,
                        source_commit_sha, deployment_id, created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        asset["id"],
                        workspace_id,
                        asset["name"],
                        asset["kind"],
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
                conn, current["workspace_id"], asset_id, asset.get("links")
            )
            conn.execute(
                """
                UPDATE assets SET
                    name = %s, kind = %s, description = %s, owner = %s,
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
            "executedAs": row["executed_as"],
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
                    id, workspace_id, action, status, initiator, executed_as,
                    target_revision, rationale, source_commit, source_repository,
                    source_manifest_path, created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    deployment_id,
                    workspace_id,
                    data["action"],
                    data.get("status", "queued"),
                    data.get("initiator", ""),
                    data.get("executedAs", data.get("initiator", "")),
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
                        last_synced_commit, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                                    id, workspace_id, name, kind, description, owner,
                                    classification, freshness_sla, schema_version,
                                    contract, project_profile, service_principal,
                                    configuration, trust, source_provider,
                                    source_repository, source_manifest_path,
                                    source_commit_sha, created_at, updated_at
                                ) VALUES (
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                                )
                                """,
                                (
                                    asset_id,
                                    workspace_id,
                                    asset["name"],
                                    asset["kind"],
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
                                name = %s, kind = %s, description = %s, owner = %s,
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
