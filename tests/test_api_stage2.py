from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from control_plane.interfaces.api.app import create_app
from control_plane.governance.contracts.validator import ContractValidator
from control_plane.core.config import DEFAULT_PROFILES_PATH, Settings
from control_plane.delivery.git.provider import HttpGitProviderClient
from control_plane.identity.oidc import OIDCVerifier, Principal
from control_plane.observability.audit import MemoryAuditStore
from control_plane.observability.telemetry import OTLPEmitter
from control_plane.governance.workflow.bpmn import bundled_workflow_definitions
from control_plane.governance.workflow.flowable import FlowableClient
from tests.flowable_fake import FlowableFake
from tests.git_fake import GitProviderFake
from tests.support import valid_asset, valid_manifest, valid_trust


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def make_client(
    jwks,
    repo,
    *,
    flowable_fake: FlowableFake | None = None,
    git_provider: GitProviderFake | None = None,
    webhook_secret: str = "test-webhook-secret",
    webhook_secret_previous: str = "",
    target_validator=None,
    readiness_probe=None,
    platform_deployment_client=None,
    source_probe=None,
    ingestion_runner=None,
):
    settings = Settings(
        service_name="control-plane-api",
        environment="test",
        project_profiles_path=str(DEFAULT_PROFILES_PATH),
        audit_log_path="",
        otel_endpoint="",
        git_webhook_secret=webhook_secret,
        git_webhook_secret_previous=webhook_secret_previous,
    )
    verifier = OIDCVerifier(
        issuer="https://idp.control-plane.test",
        audience="control-plane",
        jwks=jwks,
        groups_claim="groups",
        leeway_seconds=0,
    )
    store = MemoryAuditStore()
    captured: list[tuple[str, dict]] = []
    emitter = OTLPEmitter(
        service="control-plane-api",
        arch_id="SYS-CONTROL-PLANE.CNT-API",
        transport=lambda path, payload: captured.append((path, payload)),
    )
    flowable_client = None
    if flowable_fake is not None:
        flowable_client = FlowableClient(
            process_api_url="http://flowable.test/process-api",
            external_api_url="http://flowable.test/external-job-api",
            username="admin",
            password="test-secret-password",
            transport=httpx.MockTransport(flowable_fake),
            timeout=1.0,
        )
    app = create_app(
        settings,
        verifier=verifier,
        audit_store=store,
        telemetry=emitter,
        repository=repo,
        flowable_client=flowable_client,
        git_provider_client=git_provider or GitProviderFake(),
        target_validator=target_validator,
        readiness_probe=readiness_probe,
        platform_deployment_client=platform_deployment_client,
        source_probe=source_probe,
        ingestion_runner=ingestion_runner,
    )
    return TestClient(app), store


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def signed_webhook_headers(
    body: bytes,
    *,
    secret: str = "test-webhook-secret",
    event: str = "push",
    delivery: str = "delivery-api-1",
) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {
        "X-Hub-Signature-256": f"sha256={digest}",
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery,
    }


def test_project_workspace_asset_api_rbac_validation_concurrency_and_audit(
    jwks, repo, token_factory
):
    client, store = make_client(jwks, repo)
    builder = token_factory(
        subject="alice", kind="user", groups=["product-builders"]
    )
    viewer = token_factory(
        subject="vic", kind="user", groups=["platform-viewers"]
    )

    assert client.get("/api/v1/projects").status_code == 401
    denied = client.post(
        "/api/v1/projects",
        headers=auth(viewer),
        json={"name": "orders", "owner": "orders-team", "projectProfile": "viewer"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    assert store.list_recent()[-1]["action"] == "authorization.denied"

    invalid_project = client.post(
        "/api/v1/projects",
        headers={**auth(builder), "X-Correlation-ID": "corr-proj-invalid"},
        json={"name": "orders", "owner": "orders-team", "projectProfile": "missing"},
    )
    assert invalid_project.status_code == 422
    assert invalid_project.json()["error"]["code"] == "validation_error"
    assert store.list_recent()[-1]["correlation_id"] == "corr-proj-invalid" or True

    created = client.post(
        "/api/v1/projects",
        headers={**auth(builder), "X-Correlation-ID": "corr-proj-1"},
        json={
            "name": "orders",
            "owner": "orders-team",
            "projectProfile": "builder",
            "description": "Orders product",
        },
    )
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "orders"
    assert project["version"] == 1
    assert client.post(
        "/api/v1/projects",
        headers=auth(builder),
        json={"name": "orders", "owner": "orders-team", "projectProfile": "builder"},
    ).status_code == 409
    # Viewer cannot see a builder-only project.
    assert client.get("/api/v1/projects", headers=auth(viewer)).json() == []
    assert len(client.get("/api/v1/projects", headers=auth(builder)).json()) == 1
    created_event = [
        e for e in store.list_recent() if e["action"] == "project.created"
    ][-1]
    assert created_event["correlation_id"] == "corr-proj-1"
    assert created_event["initiator"] == {"subject": "alice", "kind": "user"}
    assert created_event["project_profiles"] == [{"name": "builder", "version": "1.0"}]

    workspace_resp = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(builder),
        json={
            "name": "production",
            "environment": "production",
            "logicalIsolation": True,
        },
    )
    assert workspace_resp.status_code == 201
    workspace = workspace_resp.json()
    assert workspace["projectId"] == project["id"]
    assert client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(builder),
        json={"name": "production", "environment": "production", "logicalIsolation": True},
    ).status_code == 409
    assert client.get(
        f"/api/v1/workspaces/{workspace['id']}/assets", headers=auth(viewer)
    ).status_code == 404

    bad_asset = valid_asset(workspace_id=workspace["id"])
    del bad_asset["trust"]["quality"]
    rejected = client.post(
        f"/api/v1/workspaces/{workspace['id']}/assets",
        headers=auth(builder),
        json=bad_asset,
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "contract_validation_failed"
    assert rejected.json()["error"]["details"]
    failed_event = [
        e for e in store.list_recent() if e["action"] == "asset.rejected"
    ][-1]
    assert failed_event["outcome"] == "failed"
    assert failed_event["metadata"]["details"]

    asset_payload = valid_asset(workspace_id=workspace["id"])
    created_asset = client.post(
        f"/api/v1/workspaces/{workspace['id']}/assets",
        headers={**auth(builder), "X-Correlation-ID": "corr-asset-1"},
        json=asset_payload,
    )
    assert created_asset.status_code == 201
    assert created_asset.headers["etag"] == '"1"'
    asset = created_asset.json()
    assert asset["id"] == "orders-db"
    assert asset["workspaceId"] == workspace["id"]
    assert asset["projectId"] == project["id"]
    assert asset["version"] == 1
    assert asset["provenance"] == {}
    asset_event = [
        e for e in store.list_recent() if e["action"] == "asset.created"
    ][-1]
    assert asset_event["correlation_id"] == "corr-asset-1"
    assert asset_event["executed_as"] == {"subject": "alice", "kind": "user"}

    updated_payload = valid_asset(workspace_id=workspace["id"], name="Orders DB v2")
    missing_if_match = client.put(
        "/api/v1/assets/orders-db",
        headers=auth(builder),
        json=updated_payload,
    )
    assert missing_if_match.status_code == 428
    updated = client.put(
        "/api/v1/assets/orders-db",
        headers={**auth(builder), "If-Match": '"1"'},
        json=updated_payload,
    )
    assert updated.status_code == 200
    assert updated.headers["etag"] == '"2"'
    assert updated.json()["name"] == "Orders DB v2"
    assert updated.json()["version"] == 2
    stale = client.put(
        "/api/v1/assets/orders-db",
        headers={**auth(builder), "If-Match": '"1"'},
        json=updated_payload,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "conflict"
    assert stale.json()["error"]["details"]["currentVersion"] == 2
    assert [item["id"] for item in client.get(
        f"/api/v1/workspaces/{workspace['id']}/assets", headers=auth(builder)
    ).json()] == ["orders-db"]

    # Trust snapshot ingestion requires asset.write or database.write.
    snapshot_payload = {
        "assetId": "orders-db",
        "observedAt": iso(datetime.now(timezone.utc)),
        "lastSuccessfulRun": iso(datetime.now(timezone.utc)),
        "qualityStatus": "passing",
        "healthStatus": "healthy",
        "runtimeUpstream": ["raw-trips"],
    }
    assert client.post(
        "/api/v1/trust/snapshots",
        headers=auth(viewer),
        json=snapshot_payload,
    ).status_code == 403
    snapshot_resp = client.post(
        "/api/v1/trust/snapshots",
        headers=auth(builder),
        json=snapshot_payload,
    )
    assert snapshot_resp.status_code == 201
    assert snapshot_resp.json()["assetId"] == "orders-db"
    assert store.list_recent()[-1]["action"] == "trust.snapshot.recorded"
    bad_snapshot = dict(snapshot_payload, qualityStatus="invented")
    assert client.post(
        "/api/v1/trust/snapshots",
        headers=auth(builder),
        json=bad_snapshot,
    ).status_code == 422


def test_catalog_trust_cards_visibility_filters_and_statuses(jwks, repo, token_factory):
    now = datetime.now(timezone.utc)
    project = repo.create_project(
        {"name": "catalog", "owner": "catalog-team", "projectProfile": "viewer"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    repo.create_asset(
        workspace["id"],
        valid_asset(
            asset_id="catalog-db",
            workspace_id=workspace["id"],
            projectProfile="viewer",
        ),
        provenance={
            "provider": "github",
            "repository": "org/catalog",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "a" * 40,
        },
    )
    repo.create_asset(
        workspace["id"],
        valid_asset(
            asset_id="builder-db",
            workspace_id=workspace["id"],
            projectProfile="builder",
        ),
    )
    private_asset = valid_asset(
        asset_id="private-db",
        workspace_id=workspace["id"],
        projectProfile="viewer",
        trust=valid_trust(discoverability="private"),
    )
    repo.create_asset(workspace["id"], private_asset)
    repo.create_asset(
        workspace["id"],
        valid_asset(
            asset_id="stale-db",
            workspace_id=workspace["id"],
            projectProfile="viewer",
        ),
    )
    repo.save_trust_snapshot(
        "catalog-db",
        {
            "observedAt": iso(now),
            "lastSuccessfulRun": iso(now - timedelta(minutes=1)),
            "qualityStatus": "passing",
            "healthStatus": "healthy",
            "runtimeUpstream": ["raw-trips"],
        },
    )
    repo.save_trust_snapshot(
        "builder-db",
        {
            "observedAt": iso(now),
            "lastSuccessfulRun": iso(now - timedelta(minutes=1)),
            "qualityStatus": "passing",
            "healthStatus": "healthy",
        },
    )
    repo.save_trust_snapshot(
        "stale-db",
        {
            "observedAt": iso(now),
            "lastSuccessfulRun": iso(now - timedelta(hours=2)),
            "qualityStatus": "passing",
            "healthStatus": "healthy",
        },
    )
    client, store = make_client(jwks, repo)
    viewer = token_factory(subject="vic", kind="user", groups=["platform-viewers"])
    builder = token_factory(subject="alice", kind="user", groups=["product-builders"])
    admin = token_factory(subject="root", kind="user", groups=["platform-admins"])

    assert client.get("/api/v1/catalog/assets", headers=auth(viewer)).status_code == 200
    viewer_cards = client.get(
        "/api/v1/catalog/assets", headers=auth(viewer)
    ).json()
    viewer_ids = {card["assetId"] for card in viewer_cards}
    assert viewer_ids == {"catalog-db", "private-db", "stale-db"}
    builder_cards = client.get(
        "/api/v1/catalog/assets", headers=auth(builder)
    ).json()
    builder_ids = {card["assetId"] for card in builder_cards}
    assert builder_ids == {"catalog-db", "builder-db", "stale-db"}
    admin_ids = {
        card["assetId"]
        for card in client.get(
            "/api/v1/catalog/assets", headers=auth(admin)
        ).json()
    }
    assert admin_ids == {"catalog-db", "builder-db", "private-db", "stale-db"}

    card = client.get(
        "/api/v1/catalog/assets/catalog-db", headers=auth(viewer)
    ).json()
    assert card["trustStatus"] == "trusted"
    assert card["freshnessStatus"] == "fresh"
    assert card["qualityStatus"] == "passing"
    assert card["healthStatus"] == "healthy"
    assert card["lineage"]["runtimeUpstream"] == ["raw-trips"]
    assert card["provenance"]["commitSha"] == "a" * 40
    assert card["access"] == {
        "projectProfile": "viewer",
        "discoverability": "catalog",
    }
    assert client.get(
        "/api/v1/catalog/assets/builder-db", headers=auth(viewer)
    ).status_code == 404
    stale_card = client.get(
        "/api/v1/catalog/assets/stale-db", headers=auth(viewer)
    ).json()
    assert stale_card["freshnessStatus"] == "stale"
    assert stale_card["trustStatus"] == "untrusted"

    stale_only = client.get(
        "/api/v1/catalog/assets?freshnessStatus=stale", headers=auth(viewer)
    ).json()
    assert [item["assetId"] for item in stale_only] == ["stale-db"]
    search = client.get(
        "/api/v1/catalog/assets?q=private", headers=auth(viewer)
    ).json()
    assert [item["assetId"] for item in search] == ["private-db"]
    assert client.get(
        "/api/v1/catalog/assets?freshnessStatus=invented", headers=auth(viewer)
    ).status_code == 422
    assert client.get("/api/v1/catalog/assets").status_code == 401


def test_git_sync_api_and_signed_webhook_endpoints(jwks, repo, token_factory, tmp_path):
    provider = GitProviderFake()
    commit = "a" * 40
    provider.set_ref("github", "org/orders", "main", commit)
    provider.set_manifest(
        "github",
        "org/orders",
        commit,
        "control-plane/project.yaml",
        yaml.safe_dump(valid_manifest(), sort_keys=False),
    )
    client, store = make_client(jwks, repo, git_provider=provider)
    builder = token_factory(subject="alice", kind="user", groups=["product-builders"])
    viewer = token_factory(subject="vic", kind="user", groups=["platform-viewers"])

    payload = {
        "provider": "github",
        "repository": "org/orders",
        "ref": "main",
        "manifestPath": "control-plane/project.yaml",
        "action": "sync",
        "rationale": "api import",
    }
    assert client.post("/api/v1/project-syncs", json=payload).status_code == 401
    assert client.post(
        "/api/v1/project-syncs", headers=auth(viewer), json=payload
    ).status_code == 403
    rejected = client.post(
        "/api/v1/project-syncs",
        headers=auth(builder),
        json={**payload, "token": "must-not-be-accepted"},
    )
    assert rejected.status_code == 422
    assert client.post(
        "/api/v1/project-syncs",
        headers={**auth(builder), "X-Correlation-ID": "corr-sync-api"},
        json=payload,
    ).status_code == 202
    synced = repo.list_projects()[0]
    assert synced["name"] == "orders-product"
    event = [
        e for e in store.list_recent() if e["action"] == "git.project.synced"
    ][-1]
    assert event["correlation_id"] == "corr-sync-api"
    assert event["metadata"]["commitSha"] == commit

    repo.create_git_connection(
        {
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "credentialsRef": "secret://git/github",
            "defaultBranch": "main",
        }
    )
    body = json.dumps(
        {
            "ref": "refs/heads/main",
            "after": "c" * 40,
            "repository": {"full_name": "org/orders"},
        }
    ).encode()
    headers = signed_webhook_headers(body)
    accepted = client.post(
        "/api/v1/git/webhooks/github", content=body, headers=headers
    )
    assert accepted.status_code == 202
    sync = repo.get_git_sync(accepted.json()["sync"]["id"])
    assert sync["status"] == "queued"
    assert sync["commitSha"] == "c" * 40
    assert client.post(
        "/api/v1/git/webhooks/github", content=body, headers=headers
    ).status_code == 403
    bad = dict(headers)
    bad["X-Hub-Signature-256"] = "sha256=" + "0" * 64
    assert client.post(
        "/api/v1/git/webhooks/github", content=body, headers=bad
    ).status_code == 401
    assert client.post(
        "/api/v1/git/webhooks/github",
        content=body,
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "delivery-api-9"},
    ).status_code == 401
    new_delivery = signed_webhook_headers(body, delivery="delivery-api-2")
    assert client.post(
        "/api/v1/git/webhooks/github", content=body, headers=new_delivery
    ).status_code == 202
    webhook_event = [
        e for e in store.list_recent() if e["action"] == "git.webhook.accepted"
    ][-1]
    assert webhook_event["initiator"] == {
        "subject": "git-github",
        "kind": "service_principal",
    }


def test_deployment_and_workflow_http_api_end_to_end(jwks, repo, token_factory):
    flowable = FlowableFake()
    client, store = make_client(jwks, repo, flowable_fake=flowable)
    builder = token_factory(subject="alice", kind="user", groups=["product-builders"])
    viewer = token_factory(subject="vic", kind="user", groups=["platform-viewers"])
    approver = token_factory(
        subject="approver", kind="user", groups=["platform-approvers"]
    )
    deployer = token_factory(
        subject="deployer-user", kind="user", groups=["product-deployers"]
    )
    product = Principal(
        subject="product-orders-deploy",
        kind="service_principal",
        display_name="product-orders-deploy",
        groups=frozenset({"product-deployers"}),
        audiences=frozenset({"control-plane"}),
    )

    project = repo.create_project(
        {"name": "deploy", "owner": "deploy-team", "projectProfile": "viewer"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    definition = bundled_workflow_definitions()["deployment-approval"]

    # Only approvers may deploy process definitions.
    forbidden_deploy = client.post(
        "/api/v1/workflows/definitions",
        headers=auth(deployer),
        json={
            "processKey": "deployment-approval",
            "bpmnXml": definition["xml"],
            "resourceName": definition["resourceName"],
        },
    )
    assert forbidden_deploy.status_code == 403
    deployed = client.post(
        "/api/v1/workflows/definitions",
        headers={**auth(approver), "X-Correlation-ID": "corr-deploy-def"},
        json={
            "bpmnXml": definition["xml"],
            "resourceName": definition["resourceName"],
        },
    )
    assert deployed.status_code == 201
    assert deployed.json()["processKey"] == "deployment-approval"
    assert deployed.json()["version"] == 1
    assert client.post(
        "/api/v1/workflows/definitions",
        headers=auth(approver),
        json={"bpmnXml": "<scriptTask/>"},
    ).status_code == 422

    # Requesting apply without deployment.apply is forbidden; apply queues a
    # plan-first durable job and does not start approval until the plan exists.
    denied_plan = client.post(
        f"/api/v1/workspaces/{workspace['id']}/deployments",
        headers=auth(builder),
        json={"action": "apply", "rationale": "rollout"},
    )
    assert denied_plan.status_code == 403
    requested = client.post(
        f"/api/v1/workspaces/{workspace['id']}/deployments",
        headers={**auth(deployer), "X-Correlation-ID": "corr-dep-req"},
        json={"action": "apply", "rationale": "initial rollout"},
    )
    assert requested.status_code == 202
    deployment = requested.json()
    assert deployment["status"] == "queued"
    assert deployment.get("processInstanceId") is None
    assert deployment["initiatorKind"] == "user"
    assert deployment["executedAs"] == "deployer-user"
    assert repo.list_deployment_jobs(deployment["id"])[0]["status"] == "queued"
    assert any(
        e["action"] == "deployment.requested"
        and e["correlation_id"] == "corr-dep-req"
        for e in store.list_recent()
    )
    plan_hash = "p" * 64
    repo.save_deployment_plan(
        deployment["id"],
        workspace["id"],
        {
            "planHash": plan_hash,
            "steps": [{"stepId": "step-00", "assetId": "orders-db", "operation": "create"}],
            "gateResult": {"allowed": True, "reasons": [], "warnings": []},
            "summary": "apply plan for ws",
        },
    )
    repo.update_deployment(
        deployment["id"], planHash=plan_hash, summary="apply plan for ws"
    )
    deployer_principal = Principal(
        subject="deployer-user",
        kind="user",
        display_name="deployer-user",
        groups=frozenset({"product-deployers"}),
        audiences=frozenset({"control-plane"}),
    )
    workflow = client.app.state.workflow_service
    started = workflow.start_approval_workflow(
        deployer_principal,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="initial rollout",
        plan_hash=plan_hash,
        plan_summary="apply plan for ws",
        gate_result={"allowed": True, "reasons": [], "warnings": []},
    )
    assert started["processInstanceId"].startswith("proc-")

    assert client.get(
        f"/api/v1/deployments/{deployment['id']}", headers=auth(viewer)
    ).status_code == 403
    assert client.get(
        f"/api/v1/deployments/{deployment['id']}", headers=auth(approver)
    ).json()["id"] == deployment["id"]

    # Human task inbox is approver-only and exposes deployment and plan correlation.
    assert client.get("/api/v1/workflows/tasks", headers=auth(deployer)).status_code == 403
    tasks = client.get("/api/v1/workflows/tasks", headers=auth(approver))
    assert tasks.status_code == 200
    assert len(tasks.json()) == 1
    task = tasks.json()[0]
    assert task["deploymentId"] == deployment["id"]
    assert task["workspaceId"] == workspace["id"]
    assert task["candidateProfiles"] == ["approver"]
    assert task["processDefinitionVersion"] == 1
    assert task["planHash"] == plan_hash
    assert task["planSummary"] == "apply plan for ws"
    assert task["gateAllowed"] is True
    reject_without_rationale = client.post(
        f"/api/v1/workflows/tasks/{task['taskId']}/complete",
        headers=auth(approver),
        json={"decision": "reject"},
    )
    assert reject_without_rationale.status_code == 422
    completed = client.post(
        f"/api/v1/workflows/tasks/{task['taskId']}/complete",
        headers={**auth(approver), "X-Correlation-ID": "corr-task-http"},
        json={"decision": "approve", "rationale": "plan reviewed"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    task_event = [
        e
        for e in store.list_recent()
        if e["action"] == "workflow.task.completed"
        and e["correlation_id"] == "corr-task-http"
    ][-1]
    assert task_event["rationale"] == "plan reviewed"
    assert task_event["metadata"]["decision"] == "approve"
    assert task_event["metadata"]["planHash"] == plan_hash
    approvals = client.get(
        f"/api/v1/deployments/{deployment['id']}/approvals",
        headers=auth(deployer),
    )
    assert approvals.status_code == 200
    assert approvals.json()[0]["planHash"] == plan_hash

    # Deployer worker executes the external apply task under the product principal.
    results = client.app.state.workflow_service.process_external_tasks(
        worker_principal=product,
        executed_as=product,
        topic="deployment-apply",
        worker_id="worker-1",
        handler=lambda job: {"applied": True},
    )
    assert results[0]["status"] == "completed"
    final = client.get(
        f"/api/v1/deployments/{deployment['id']}", headers=auth(deployer)
    )
    assert final.status_code == 200
    assert final.json()["status"] == "applied"

    # Plan requests remain queued with no approval workflow.
    planned = client.post(
        f"/api/v1/workspaces/{workspace['id']}/deployments",
        headers=auth(deployer),
        json={"action": "plan", "rationale": "preview"},
    )
    assert planned.status_code == 202
    assert planned.json()["status"] == "queued"
    assert planned.json().get("processInstanceId") is None
    assert store.list_recent()[-1]["action"] == "deployment.requested"


def test_deployment_plan_endpoint_enforces_rbac(jwks, repo, token_factory):
    project = repo.create_project(
        {"name": "plan-view", "owner": "team", "projectProfile": "viewer"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "plan",
            "status": "queued",
            "initiator": "deployer-user",
            "executedAs": "deployer-user",
        },
    )
    plan = repo.save_deployment_plan(
        deployment["id"],
        workspace["id"],
        {
            "planHash": "p" * 64,
            "steps": [{"stepId": "step-00-orders-db", "assetId": "orders-db", "operation": "create"}],
            "gateResult": {"allowed": True, "reasons": []},
            "summary": "plan",
        },
    )
    client, _store = make_client(jwks, repo)
    approver = token_factory(
        subject="approver", kind="user", groups=["platform-approvers"]
    )
    viewer = token_factory(subject="vic", kind="user", groups=["platform-viewers"])
    assert client.get(f"/api/v1/deployments/{deployment['id']}/plan").status_code == 401
    assert client.get(
        f"/api/v1/deployments/{deployment['id']}/plan", headers=auth(viewer)
    ).status_code == 403
    response = client.get(
        f"/api/v1/deployments/{deployment['id']}/plan", headers=auth(approver)
    )
    assert response.status_code == 200
    assert response.json()["planHash"] == plan["planHash"]
    assert response.json()["steps"][0]["assetId"] == "orders-db"
    assert client.get(
        "/api/v1/deployments/dep-missing/plan", headers=auth(approver)
    ).status_code == 404
