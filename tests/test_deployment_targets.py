from __future__ import annotations

import pytest

from control_plane.core.errors import ValidationError
from tests.test_api_stage2 import auth, make_client


class FakeTargetValidator:
    def __init__(self) -> None:
        self.result = {"healthy": True, "details": {"kind": "fake"}}

    def check(self, target):
        return self.result


def _tokens(token_factory):
    return {
        "admin": token_factory(subject="admin", kind="user", groups=["platform-admins"]),
        "builder": token_factory(subject="alice", kind="user", groups=["product-builders"]),
        "deployer": token_factory(subject="bob", kind="user", groups=["product-deployers"]),
        "approver": token_factory(subject="carol", kind="user", groups=["platform-approvers"]),
        "viewer": token_factory(subject="vic", kind="user", groups=["platform-viewers"]),
    }


def _client(jwks, repo):
    from tests.test_api_stage2 import make_client as base
    return base(jwks, repo)


def test_deployment_target_registration_rbac_smoke_and_workspace_pinning(jwks, repo, token_factory):
    validator = FakeTargetValidator()
    from tests.test_api_stage2 import make_client
    client, store = make_client(jwks, repo, target_validator=validator)
    tokens = _tokens(token_factory)

    assert client.get("/api/v1/deployment-targets", headers=auth(tokens["viewer"])).status_code == 200
    denied = client.post(
        "/api/v1/deployment-targets",
        headers=auth(tokens["builder"]),
        json={"name": "bad", "kind": "compose"},
    )
    assert denied.status_code == 403
    invalid = client.post(
        "/api/v1/deployment-targets",
        headers=auth(tokens["admin"]),
        json={"name": "bad", "kind": "compose", "credentialsRef": "inline-secret"},
    )
    assert invalid.status_code == 422
    invalid_secret = client.post(
        "/api/v1/deployment-targets",
        headers=auth(tokens["admin"]),
        json={"name": "bad", "kind": "compose", "configuration": {"password": "x"}},
    )
    assert invalid_secret.status_code == 422
    created = client.post(
        "/api/v1/deployment-targets",
        headers=auth(tokens["admin"]),
        json={
            "name": "compose-local",
            "kind": "compose",
            "region": "local",
            "capabilities": ["database", "stream"],
            "credentialsRef": "secret://control-plane/portainer",
            "configuration": {"runtime": "portainer"},
            "quotas": {"maxAssets": 10},
            "networkPolicy": {"isolated": True, "allowedEgress": ["kafka:9092"]},
        },
    )
    assert created.status_code == 201, created.text
    target = created.json()
    assert target["kind"] == "compose"
    assert target["logical"] is False
    assert target["healthStatus"] == "unknown"
    assert target["capabilities"] == ["database", "stream"]
    assert store.list_recent()[-1]["action"] == "deployment_target.created"

    smoke_denied = client.post(
        f"/api/v1/deployment-targets/{target['id']}/smoke",
        headers=auth(tokens["builder"]),
    )
    assert smoke_denied.status_code == 403
    smoked = client.post(
        f"/api/v1/deployment-targets/{target['id']}/smoke",
        headers=auth(tokens["deployer"]),
    )
    assert smoked.status_code == 200
    assert smoked.json()["healthStatus"] == "healthy"
    assert smoked.json()["healthCheckedAt"] is not None
    assert store.list_recent()[-1]["action"] == "deployment_target.smoke_passed"

    validator.result = {"healthy": False, "details": {"reason": "portainer_unavailable"}}
    failed_smoke = client.post(
        f"/api/v1/deployment-targets/{target['id']}/smoke",
        headers=auth(tokens["deployer"]),
    )
    assert failed_smoke.status_code == 200
    assert failed_smoke.json()["healthStatus"] == "unhealthy"
    assert store.list_recent()[-1]["action"] == "deployment_target.smoke_failed"
    validator.result = {"healthy": True, "details": {"kind": "fake"}}
    client.post(
        f"/api/v1/deployment-targets/{target['id']}/smoke",
        headers=auth(tokens["deployer"]),
    )

    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "target-project", "owner": "team", "projectProfile": "viewer"},
    ).json()
    unknown_target = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={
            "name": "bad-ws",
            "environment": "production",
            "logicalIsolation": True,
            "deploymentTargetId": "dt-missing",
        },
    )
    assert unknown_target.status_code == 422
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={
            "name": "pinned",
            "environment": "production",
            "logicalIsolation": False,
            "deploymentTargetId": target["id"],
        },
    )
    assert workspace.status_code == 201
    assert workspace.json()["deploymentTargetId"] == target["id"]
    moved_denied = client.put(
        f"/api/v1/workspaces/{workspace.json()['id']}/target",
        headers=auth(tokens["builder"]),
        json={"deploymentTargetId": None},
    )
    assert moved_denied.status_code == 403
    moved = client.put(
        f"/api/v1/workspaces/{workspace.json()['id']}/target",
        headers=auth(tokens["deployer"]),
        json={"deploymentTargetId": None},
    )
    assert moved.status_code == 200
    assert moved.json()["deploymentTargetId"] is None
    assert any(event["action"] == "workspace.target.changed" for event in store.list_recent())


def test_cross_workspace_link_requires_approval_classification_and_sod(jwks, repo, token_factory):
    from tests.support import valid_asset
    client, store = make_client(jwks, repo)
    tokens = _tokens(token_factory)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "cross-project", "owner": "team", "projectProfile": "viewer"},
    ).json()
    ws_a = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "alpha", "environment": "production", "logicalIsolation": True},
    ).json()
    ws_b = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "beta", "environment": "production", "logicalIsolation": True},
    ).json()
    asset_a = valid_asset(asset_id="alpha-db", workspace_id=ws_a["id"])
    asset_b = valid_asset(asset_id="beta-db", workspace_id=ws_b["id"])
    for ws, asset in ((ws_a, asset_a), (ws_b, asset_b)):
        created = client.post(
            f"/api/v1/workspaces/{ws['id']}/assets",
            headers=auth(tokens["builder"]),
            json=asset,
        )
        assert created.status_code == 201, created.text

    # Unapproved cross-workspace link is rejected by the repository/API.
    linked = {**asset_a, "links": [
        {
            "role": "source",
            "targetAssetId": "beta-db",
            "protocol": "iceberg-rest",
            "dataClassification": "confidential",
        }
    ]}
    rejected = client.put(
        "/api/v1/assets/alpha-db",
        headers={**auth(tokens["builder"]), "If-Match": '"1"'},
        json=linked,
    )
    assert rejected.status_code == 422
    assert any(
        "cross-workspace" in item["message"]
        for item in rejected.json()["error"]["details"]
    )

    low_class = client.post(
        "/api/v1/cross-workspace-links",
        headers=auth(tokens["builder"]),
        json={
            "assetId": "alpha-db",
            "targetAssetId": "beta-db",
            "role": "source",
            "protocol": "iceberg-rest",
            "dataClassification": "public",
            "rationale": "too low classification",
        },
    )
    assert low_class.status_code == 422
    requested = client.post(
        "/api/v1/cross-workspace-links",
        headers=auth(tokens["builder"]),
        json={
            "assetId": "alpha-db",
            "targetAssetId": "beta-db",
            "role": "source",
            "protocol": "iceberg-rest",
            "dataClassification": "confidential",
            "rationale": "share anonymous trips",
        },
    )
    assert requested.status_code == 201, requested.text
    request = requested.json()
    assert request["status"] == "pending"
    assert store.list_recent()[-1]["action"] == "cross_workspace_link.requested"

    assert client.post(
        f"/api/v1/cross-workspace-links/{request['id']}/approve",
        headers=auth(tokens["approver"]),
        json={"rationale": "  "},
    ).status_code == 422
    approved = client.post(
        f"/api/v1/cross-workspace-links/{request['id']}/approve",
        headers=auth(tokens["approver"]),
        json={"rationale": "classification reviewed"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approvedBy"] == "carol"
    assert store.list_recent()[-1]["action"] == "cross_workspace_link.approved"

    updated = client.put(
        "/api/v1/assets/alpha-db",
        headers={**auth(tokens["builder"]), "If-Match": '"1"'},
        json=linked,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["links"][0]["targetAssetId"] == "beta-db"

    listed = client.get("/api/v1/cross-workspace-links", headers=auth(tokens["approver"]))
    assert listed.status_code == 200
    assert any(item["id"] == request["id"] for item in listed.json())
    assert client.get("/api/v1/cross-workspace-links", headers=auth(tokens["builder"])).status_code == 403
