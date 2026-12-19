from __future__ import annotations

from control_plane.identity.oidc import Principal
from tests.test_api_stage2 import auth, make_client


def test_service_principal_registration_listing_and_rbac(jwks, repo, token_factory):
    client, store = make_client(jwks, repo)
    builder = token_factory(subject="alice", kind="user", groups=["product-builders"])
    viewer = token_factory(subject="vic", kind="user", groups=["platform-viewers"])

    project = client.post(
        "/api/v1/projects",
        headers=auth(builder),
        json={
            "name": "retail-orders",
            "owner": "retail-team",
            "projectProfile": "viewer",
        },
    ).json()
    payload = {
        "name": "product-retail-deploy",
        "purpose": "deploy",
        "projectProfile": "deployer",
    }
    assert client.post(
        f"/api/v1/projects/{project['id']}/service-principals",
        json=payload,
    ).status_code == 401
    assert client.post(
        f"/api/v1/projects/{project['id']}/service-principals",
        headers=auth(viewer),
        json=payload,
    ).status_code == 403
    invalid = client.post(
        f"/api/v1/projects/{project['id']}/service-principals",
        headers=auth(builder),
        json={**payload, "name": "Bad Name", "projectProfile": "missing"},
    )
    assert invalid.status_code == 422
    created = client.post(
        f"/api/v1/projects/{project['id']}/service-principals",
        headers=auth(builder),
        json=payload,
    )
    assert created.status_code == 201
    principal = created.json()
    assert principal["name"] == "product-retail-deploy"
    assert principal["projectId"] == project["id"]
    assert principal["purpose"] == "deploy"
    assert principal["projectProfile"] == "deployer"
    assert client.post(
        f"/api/v1/projects/{project['id']}/service-principals",
        headers=auth(builder),
        json=payload,
    ).status_code == 409
    listed = client.get(
        f"/api/v1/projects/{project['id']}/service-principals",
        headers=auth(viewer),
    )
    assert listed.status_code == 200
    assert [item["name"] for item in listed.json()] == ["product-retail-deploy"]
    event = [
        e for e in store.list_recent() if e["action"] == "service_principal.registered"
    ][-1]
    assert event["resource"] == {
        "type": "service_principal",
        "id": "product-retail-deploy",
    }
    assert event["initiator"] == {"subject": "alice", "kind": "user"}


def test_workspace_deployment_history_and_project_teardown_reuse(
    jwks, repo, token_factory
):
    client, store = make_client(jwks, repo)
    builder = token_factory(subject="alice", kind="user", groups=["product-builders"])
    deployer = token_factory(subject="dan", kind="user", groups=["product-deployers"])
    viewer = token_factory(subject="vic", kind="user", groups=["platform-viewers"])

    project = client.post(
        "/api/v1/projects",
        headers=auth(builder),
        json={
            "name": "teardown-product",
            "owner": "teardown-team",
            "projectProfile": "viewer",
        },
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(builder),
        json={
            "name": "production",
            "environment": "production",
            "logicalIsolation": True,
        },
    ).json()
    assert client.post(
        f"/api/v1/projects/{project['id']}/service-principals",
        headers=auth(builder),
        json={
            "name": "product-teardown-deploy",
            "purpose": "deploy",
            "projectProfile": "deployer",
        },
    ).status_code == 201
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "apply",
            "status": "awaiting_approval",
            "initiator": "dan",
            "executedAs": "dan",
            "rationale": "history",
        },
    )
    assert client.get(
        f"/api/v1/workspaces/{workspace['id']}/deployments",
        headers=auth(viewer),
    ).status_code == 403
    history = client.get(
        f"/api/v1/workspaces/{workspace['id']}/deployments",
        headers=auth(deployer),
    )
    assert history.status_code == 200
    assert [item["id"] for item in history.json()] == [deployment["id"]]
    assert history.json()[0]["status"] == "awaiting_approval"

    assert client.delete(
        f"/api/v1/projects/{project['id']}", headers=auth(viewer)
    ).status_code == 403
    deleted = client.delete(
        f"/api/v1/projects/{project['id']}", headers=auth(builder)
    )
    assert deleted.status_code == 204
    assert client.get(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(builder),
    ).status_code == 404
    assert repo.get_service_principal("product-teardown-deploy") is None
    assert repo.get_workspace(workspace["id"]) is None
    assert any(
        e["action"] == "project.deleted" and e["resource"]["id"] == project["id"]
        for e in store.list_recent()
    )
    # Deleted project names and service-principal bindings can be recreated.
    recreated = client.post(
        "/api/v1/projects",
        headers=auth(builder),
        json={
            "name": "teardown-product",
            "owner": "teardown-team",
            "projectProfile": "viewer",
        },
    )
    assert recreated.status_code == 201
    assert client.post(
        f"/api/v1/projects/{recreated.json()['id']}/service-principals",
        headers=auth(builder),
        json={
            "name": "product-teardown-deploy",
            "purpose": "deploy",
            "projectProfile": "deployer",
        },
    ).status_code == 201


def test_bootstrap_principal_shape_is_service_principal():
    principal = Principal(
        subject="control-plane-bootstrap",
        kind="service_principal",
        display_name="control-plane-bootstrap",
        groups=frozenset({"platform-approvers"}),
        audiences=frozenset({"control-plane"}),
    )
    assert principal.kind == "service_principal"
