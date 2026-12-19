from __future__ import annotations

import psycopg
import pytest
from psycopg.rows import dict_row

from control_plane.core.config import DEFAULT_PROFILES_PATH
from control_plane.core.errors import ConflictError, NotFoundError
from control_plane.persistence.migrations import apply_migrations, rollback_all
from control_plane.identity.profiles import load_profile_registry
from control_plane.persistence.repository import PostgresRepository
from tests.pg_helpers import require_database
from tests.support import valid_asset, valid_manifest


def test_project_workspace_asset_crud_and_optimistic_concurrency(repo):
    project = repo.create_project(
        {
            "name": "orders-product",
            "owner": "orders-team",
            "description": "Orders",
            "projectProfile": "builder",
        }
    )
    assert project["id"].startswith("proj-")
    assert project["name"] == "orders-product"
    assert project["version"] == 1
    assert [p["id"] for p in repo.list_projects()] == [project["id"]]
    with pytest.raises(ConflictError):
        repo.create_project(
            {
                "name": "orders-product",
                "owner": "orders-team",
                "projectProfile": "builder",
            }
        )

    workspace = repo.create_workspace(
        project["id"],
        {
            "name": "production",
            "environment": "production",
            "logicalIsolation": True,
        },
    )
    assert workspace["projectId"] == project["id"]
    assert [w["id"] for w in repo.list_workspaces(project["id"])] == [
        workspace["id"]
    ]
    with pytest.raises(NotFoundError):
        repo.create_workspace(
            "proj-missing",
            {
                "name": "production",
                "environment": "production",
                "logicalIsolation": True,
            },
        )

    asset = valid_asset(workspace_id=workspace["id"])
    created = repo.create_asset(workspace["id"], asset)
    assert created["id"] == "orders-db"
    assert created["workspaceId"] == workspace["id"]
    assert created["projectId"] == project["id"]
    assert created["version"] == 1
    assert created["links"] == []
    assert repo.get_asset("orders-db")["id"] == "orders-db"

    updated_payload = valid_asset(workspace_id=workspace["id"], name="Updated DB")
    updated = repo.update_asset("orders-db", updated_payload, expected_version=1)
    assert updated["name"] == "Updated DB"
    assert updated["version"] == 2
    with pytest.raises(ConflictError) as conflict:
        repo.update_asset(
            "orders-db", updated_payload, expected_version=1
        )
    assert conflict.value.details["currentVersion"] == 2
    with pytest.raises(NotFoundError):
        repo.update_asset("missing", updated_payload, expected_version=1)


def test_asset_links_validate_targets_and_manifest_import_is_idempotent(repo):
    manifest = valid_manifest()
    result = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "a" * 40,
        },
    )
    assert result["projectId"].startswith("proj-")
    assert len(result["workspaceIds"]) == 1
    assert set(result["assetIds"]) == {"raw-trips", "orders-db"}
    assets = repo.list_all_assets()
    by_id = {item["id"]: item for item in assets}
    assert by_id["orders-db"]["links"] == [
        {
            "role": "source",
            "targetAssetId": "raw-trips",
            "protocol": "iceberg-rest",
            "dataClassification": "internal",
        }
    ]
    assert by_id["orders-db"]["provenance"]["commitSha"] == "a" * 40
    assert by_id["orders-db"]["provenance"]["repository"] == "org/orders"

    # Re-importing the same manifest is idempotent and preserves project/workspace ids.
    second = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "b" * 40,
        },
    )
    assert second["projectId"] == result["projectId"]
    assert second["workspaceIds"] == result["workspaceIds"]
    assert repo.list_all_assets()[1]["provenance"]["commitSha"] == "b" * 40

    # Direct asset creation rejects dangling links.
    workspace_id = result["workspaceIds"][0]
    bad = valid_asset(
        asset_id="bad-links",
        workspace_id=workspace_id,
        links=[{"role": "source", "targetAssetId": "missing-asset"}],
    )
    with pytest.raises(Exception) as exc:
        repo.create_asset(workspace_id, bad)
    assert getattr(exc.value, "status_code", None) in (404, 422)


def test_trust_snapshots_keep_history_and_latest(repo):
    project = repo.create_project(
        {"name": "orders", "owner": "orders-team", "projectProfile": "builder"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    repo.create_asset(workspace["id"], valid_asset(workspace_id=workspace["id"]))
    older = repo.save_trust_snapshot(
        "orders-db",
        {
            "observedAt": "2026-12-19T11:00:00Z",
            "lastSuccessfulRun": "2026-12-19T10:55:00Z",
            "qualityStatus": "failing",
            "healthStatus": "unhealthy",
            "runtimeUpstream": [],
        },
    )
    newer = repo.save_trust_snapshot(
        "orders-db",
        {
            "observedAt": "2026-12-19T11:59:00Z",
            "lastSuccessfulRun": "2026-12-19T11:58:00Z",
            "qualityStatus": "passing",
            "healthStatus": "healthy",
            "runtimeUpstream": ["raw-trips"],
        },
    )
    assert older["id"].startswith("snap-")
    assert repo.latest_trust_snapshot("orders-db")["id"] == newer["id"]
    assert len(repo.list_trust_snapshots("orders-db")) == 2
    with pytest.raises(NotFoundError):
        repo.save_trust_snapshot("missing", {"observedAt": "2026-12-19T11:00:00Z"})


def test_deployment_workflow_git_and_profile_persistence(repo):
    project = repo.create_project(
        {"name": "orders", "owner": "orders-team", "projectProfile": "builder"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "apply",
            "status": "queued",
            "initiator": "alice",
            "executedAs": "product-orders-deploy",
            "rationale": "initial rollout",
        },
    )
    assert deployment["id"].startswith("dep-")
    assert deployment["status"] == "queued"
    updated = repo.update_deployment(
        deployment["id"],
        status="awaiting_approval",
        processInstanceId="proc-1",
    )
    assert updated["status"] == "awaiting_approval"
    assert updated["processInstanceId"] == "proc-1"
    assert repo.get_deployment(deployment["id"])["processInstanceId"] == "proc-1"

    definition = repo.save_workflow_definition(
        {
            "processKey": "deployment-approval",
            "version": 1,
            "resourceName": "deployment_approval.bpmn20.xml",
            "deploymentId": "flow-deploy-1",
            "checksum": "c" * 64,
            "deployedBy": "alice",
        }
    )
    assert definition["processKey"] == "deployment-approval"
    assert len(repo.list_workflow_definitions()) == 1
    instance = repo.save_workflow_instance(
        {
            "processInstanceId": "proc-1",
            "processDefinitionKey": "deployment-approval",
            "processDefinitionVersion": 1,
            "deploymentId": deployment["id"],
            "workspaceId": workspace["id"],
            "businessKey": deployment["id"],
            "status": "running",
        }
    )
    assert instance["processInstanceId"] == "proc-1"
    assert repo.get_workflow_instance("proc-1")["deploymentId"] == deployment["id"]

    connection = repo.create_git_connection(
        {
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "credentialsRef": "secret://git/github",
            "defaultBranch": "main",
        }
    )
    assert connection["credentialsRef"] == "secret://git/github"
    assert repo.get_git_connection("github", "org/orders")["manifestPath"] == "control-plane/project.yaml"
    sync = repo.create_git_sync(
        {
            "provider": "github",
            "repository": "org/orders",
            "ref": "main",
            "commitSha": "d" * 40,
            "manifestPath": "control-plane/project.yaml",
            "action": "sync",
            "status": "queued",
            "requestedBy": "alice",
        }
    )
    assert sync["id"].startswith("sync-")
    synced = repo.update_git_sync(sync["id"], status="synced", projectId=project["id"])
    assert synced["status"] == "synced"
    assert repo.get_git_sync(sync["id"])["projectId"] == project["id"]

    assert repo.record_webhook_delivery(
        "github",
        "delivery-1",
        event_type="push",
        payload_sha256="e" * 64,
        status="accepted",
        sync_id=sync["id"],
    ) is True
    assert repo.record_webhook_delivery(
        "github",
        "delivery-1",
        event_type="push",
        payload_sha256="e" * 64,
        status="accepted",
    ) is False
    assert repo.get_webhook_delivery("github", "delivery-1")["syncId"] == sync["id"]

    registry = load_profile_registry(DEFAULT_PROFILES_PATH)
    repo.sync_profile_registry(registry)
    with psycopg.connect(require_database(), row_factory=dict_row) as conn:
        counts = {
            table: conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
            for table in (
                "profile_registries",
                "project_profiles",
                "security_group_bindings",
            )
        }
    assert counts["profile_registries"] >= 1
    assert counts["project_profiles"] >= len(registry.profiles)
    assert counts["security_group_bindings"] >= len(registry.group_bindings)
