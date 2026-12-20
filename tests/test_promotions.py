from __future__ import annotations

import copy

from tests.test_api_stage2 import auth, make_client
from tests.support import valid_asset


class FakePlatformDeploymentClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.fail = False
        self.plan_hash = "p" * 64

    def store_version(self, project_id, version, desired_state, *, actor):
        self.calls.append(
            {
                "action": "store_version",
                "projectId": project_id,
                "version": version,
                "desiredState": copy.deepcopy(desired_state),
                "actor": actor,
            }
        )
        if self.fail:
            from control_plane.core.errors import ServiceUnavailableError

            raise ServiceUnavailableError(
                "platform deployment api unavailable",
                code="platform_deployment_unavailable",
            )
        return {"projectId": project_id, "version": version, "sha256": "a" * 64}

    def plan(self, environment, payload):
        self.calls.append({"action": "plan", "environment": environment, "payload": copy.deepcopy(payload)})
        if self.fail:
            from control_plane.core.errors import ServiceUnavailableError

            raise ServiceUnavailableError(
                "platform deployment api unavailable",
                code="platform_deployment_unavailable",
            )
        return {
            "id": "pdep-plan-1",
            "status": "planned",
            "planHash": self.plan_hash,
            "environment": environment,
        }

    def apply(self, environment, payload):
        self.calls.append({"action": "apply", "environment": environment, "payload": copy.deepcopy(payload)})
        if self.fail:
            from control_plane.core.errors import ServiceUnavailableError

            raise ServiceUnavailableError(
                "platform deployment api unavailable",
                code="platform_deployment_unavailable",
            )
        return {
            "id": "pdep-apply-1",
            "status": "applied",
            "planHash": payload.get("planHash"),
            "environment": environment,
        }

    def rollback(self, environment, payload):
        self.calls.append({"action": "rollback", "environment": environment, "payload": copy.deepcopy(payload)})
        if self.fail:
            from control_plane.core.errors import ServiceUnavailableError

            raise ServiceUnavailableError(
                "platform deployment api unavailable",
                code="platform_deployment_unavailable",
            )
        return {
            "id": "pdep-rollback-1",
            "status": "rolled_back",
            "planHash": self.plan_hash,
            "environment": environment,
        }


def _tokens(token_factory):
    return {
        "builder": token_factory(subject="alice", kind="user", groups=["product-builders"]),
        "approver": token_factory(subject="carol", kind="user", groups=["platform-approvers"]),
        "admin": token_factory(subject="admin", kind="user", groups=["platform-admins"]),
        "viewer": token_factory(subject="vic", kind="user", groups=["platform-viewers"]),
    }


def _setup_ui_project(client, tokens, name="ui-project"):
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={
            "name": name,
            "owner": "ui-team",
            "projectProfile": "viewer",
            "deliveryMode": "ui-managed",
        },
    )
    assert project.status_code == 201, project.text
    project = project.json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "production", "environment": "production", "logicalIsolation": True},
    ).json()
    asset = valid_asset(asset_id=f"{name}-db", workspace_id=workspace["id"])
    created = client.post(
        f"/api/v1/workspaces/{workspace['id']}/assets",
        headers=auth(tokens["builder"]),
        json=asset,
    )
    assert created.status_code == 201, created.text
    return project, workspace


def test_ui_managed_versions_promotion_diff_approval_rollback_and_fail_closed(
    jwks, repo, token_factory
):
    platform = FakePlatformDeploymentClient()
    client, store = make_client(
        jwks, repo, platform_deployment_client=platform
    )
    tokens = _tokens(token_factory)
    project, _workspace = _setup_ui_project(client, tokens)
    assert client.post(
        f"/api/v1/projects/{project['id']}/versions",
        json={"sourceEnvironment": "develop"},
    ).status_code == 401
    denied = client.post(
        f"/api/v1/projects/{project['id']}/versions",
        headers=auth(tokens["viewer"]),
        json={"sourceEnvironment": "develop"},
    )
    assert denied.status_code == 403
    version = client.post(
        f"/api/v1/projects/{project['id']}/versions",
        headers=auth(tokens["builder"]),
        json={"sourceEnvironment": "develop", "rationale": "first immutable snapshot"},
    )
    assert version.status_code == 201, version.text
    v1 = version.json()
    assert v1["version"] == "v1"
    assert v1["projectId"] == project["id"]
    assert len(v1["sha256"]) == 64
    assert v1["desiredState"]["kind"] == "Project"
    assert any(e["action"] == "project.version.created" for e in store.list_recent())
    assert client.get(
        f"/api/v1/projects/{project['id']}/versions",
        headers=auth(tokens["viewer"]),
    ).json()[0]["version"] == "v1"

    # Request promotion to develop with diff (no platform call yet).
    requested = client.post(
        f"/api/v1/projects/{project['id']}/promotions",
        headers=auth(tokens["builder"]),
        json={
            "version": "v1",
            "environment": "develop",
            "sourceEnvironment": "develop",
            "action": "apply",
            "rationale": "promote v1 to develop",
        },
    )
    assert requested.status_code == 201, requested.text
    promotion = requested.json()
    assert promotion["status"] == "pending_approval"
    assert promotion["requestedBy"] == "alice"
    assert promotion["version"] == "v1"
    assert promotion["environment"] == "develop"
    assert "diff" in promotion
    assert platform.calls == []
    assert any(e["action"] == "project.promotion.requested" for e in store.list_recent())

    # Builder cannot approve; approver with separation of duties can.
    assert client.post(
        f"/api/v1/projects/{project['id']}/promotions/{promotion['id']}/approve",
        headers=auth(tokens["builder"]),
        json={"rationale": "not allowed"},
    ).status_code == 403
    approved = client.post(
        f"/api/v1/projects/{project['id']}/promotions/{promotion['id']}/approve",
        headers=auth(tokens["approver"]),
        json={"rationale": "diff reviewed and approved"},
    )
    assert approved.status_code == 200, approved.text
    applied = approved.json()
    assert applied["status"] == "applied"
    assert applied["approvedBy"] == "carol"
    assert applied["platformDeploymentId"] == "pdep-apply-1"
    assert applied["planHash"] == "p" * 64
    assert [call["action"] for call in platform.calls] == [
        "store_version",
        "plan",
        "apply",
    ]
    plan_call = platform.calls[1]
    apply_call = platform.calls[2]
    assert plan_call["environment"] == "develop"
    assert plan_call["payload"]["projectId"] == project["id"]
    assert plan_call["payload"]["versionRef"] == f"{project['id']}@v1"
    assert apply_call["payload"]["planHash"] == "p" * 64
    assert any(e["action"] == "project.promotion.approved" for e in store.list_recent())
    assert "secret://" not in str(approved.json())

    # Same requester cannot self-approve when they also have approve permission.
    self_requested = client.post(
        f"/api/v1/projects/{project['id']}/promotions",
        headers=auth(tokens["admin"]),
        json={
            "version": "v1",
            "environment": "uat",
            "sourceEnvironment": "develop",
            "action": "apply",
            "rationale": "self approval attempt",
        },
    ).json()
    self_approved = client.post(
        f"/api/v1/projects/{project['id']}/promotions/{self_requested['id']}/approve",
        headers=auth(tokens["admin"]),
        json={"rationale": "should fail separation of duties"},
    )
    assert self_approved.status_code == 409
    assert self_approved.json()["error"]["code"] == "separation_of_duties_violation"
    rejected = client.post(
        f"/api/v1/projects/{project['id']}/promotions/{self_requested['id']}/reject",
        headers=auth(tokens["approver"]),
        json={"rationale": "not needed"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert any(e["action"] == "project.promotion.rejected" for e in store.list_recent())

    # Rollback goes through the same approval and platform rollback endpoint.
    rollback_request = client.post(
        f"/api/v1/projects/{project['id']}/promotions",
        headers=auth(tokens["builder"]),
        json={
            "environment": "develop",
            "action": "rollback",
            "rationale": "rollback v1 in develop",
        },
    )
    assert rollback_request.status_code == 201, rollback_request.text
    rollback = client.post(
        f"/api/v1/projects/{project['id']}/promotions/{rollback_request.json()['id']}/approve",
        headers=auth(tokens["approver"]),
        json={"rationale": "approved rollback"},
    )
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()["status"] == "rolled_back"
    assert rollback.json()["platformDeploymentId"] == "pdep-rollback-1"
    assert platform.calls[-1]["action"] == "rollback"
    assert platform.calls[-1]["environment"] == "develop"

    # Platform outage fails closed, marks the promotion failed and audits it.
    platform.fail = True
    outage_request = client.post(
        f"/api/v1/projects/{project['id']}/promotions",
        headers=auth(tokens["builder"]),
        json={
            "version": "v1",
            "environment": "production",
            "sourceEnvironment": "uat",
            "action": "apply",
            "rationale": "outage should fail closed",
        },
    ).json()
    outage = client.post(
        f"/api/v1/projects/{project['id']}/promotions/{outage_request['id']}/approve",
        headers=auth(tokens["approver"]),
        json={"rationale": "approve despite outage"},
    )
    assert outage.status_code == 503
    assert outage.json()["error"]["code"] == "platform_deployment_unavailable"
    failed = [
        item
        for item in client.get(
            f"/api/v1/projects/{project['id']}/promotions",
            headers=auth(tokens["viewer"]),
        ).json()
        if item["id"] == outage_request["id"]
    ][0]
    assert failed["status"] == "failed"
    assert any(e["action"] == "project.promotion.failed" for e in store.list_recent())

    listed_versions = client.get(
        f"/api/v1/projects/{project['id']}/versions",
        headers=auth(tokens["viewer"]),
    )
    assert listed_versions.status_code == 200
    assert len(listed_versions.json()) == 1
