from __future__ import annotations

import copy
import json

import yaml

from tests.test_api_stage2 import auth, make_client


def _tokens(token_factory):
    return {
        "builder": token_factory(subject="alice", kind="user", groups=["product-builders"]),
        "approver": token_factory(subject="carol", kind="user", groups=["platform-approvers"]),
        "viewer": token_factory(subject="vic", kind="user", groups=["platform-viewers"]),
        "admin": token_factory(subject="admin", kind="user", groups=["platform-admins"]),
    }


def _create_project(client, token, name="orders-git", **extra):
    body = {
        "name": name,
        "owner": "orders-team",
        "projectProfile": "viewer",
        "description": "Git-managed orders project",
        **extra,
    }
    response = client.post("/api/v1/projects", headers=auth(token), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_repository_binding_proposal_base_conflict_status_drift_and_rbac(
    jwks, repo, token_factory
):
    from tests.git_fake import GitProviderFake

    provider = GitProviderFake()
    client, store = make_client(jwks, repo, git_provider=provider)
    tokens = _tokens(token_factory)
    project = _create_project(client, tokens["builder"])
    assert project["deliveryMode"] == "ui-managed"
    assert client.get(
        f"/api/v1/projects/{project['id']}", headers=auth(tokens["builder"])
    ).status_code == 200

    denied = client.put(
        f"/api/v1/projects/{project['id']}/repository",
        headers=auth(tokens["viewer"]),
        json={
            "provider": "forgejo",
            "repository": "gitci-admin/orders-project",
            "manifestPath": "project.yaml",
        },
    )
    assert denied.status_code == 403
    inline = client.put(
        f"/api/v1/projects/{project['id']}/repository",
        headers=auth(tokens["builder"]),
        json={
            "provider": "forgejo",
            "repository": "gitci-admin/orders-project",
            "manifestPath": "project.yaml",
            "credentialsRef": "plain-token",
        },
    )
    assert inline.status_code == 422
    traversal = client.put(
        f"/api/v1/projects/{project['id']}/repository",
        headers=auth(tokens["builder"]),
        json={
            "provider": "forgejo",
            "repository": "gitci-admin/orders-project",
            "manifestPath": "project.yaml",
            "credentialsRef": "secret://../escape",
        },
    )
    assert traversal.status_code == 422
    bound = client.put(
        f"/api/v1/projects/{project['id']}/repository",
        headers=auth(tokens["builder"]),
        json={
            "provider": "forgejo",
            "repository": "gitci-admin/orders-project",
            "manifestPath": "project.yaml",
            "defaultBranch": "main",
            "credentialsRef": "secret://control-plane/git/forgejo/token",
            "deliveryMode": "git-managed",
        },
    )
    assert bound.status_code == 200, bound.text
    project = bound.json()
    assert project["deliveryMode"] == "git-managed"
    assert project["source"]["provider"] == "forgejo"
    assert project["source"]["repository"] == "gitci-admin/orders-project"
    assert project["source"]["manifestPath"] == "project.yaml"
    assert project["source"]["defaultBranch"] == "main"
    assert project["source"]["credentialsRef"] == "secret://control-plane/git/forgejo/token"
    assert store.list_recent()[-1]["action"] == "git.repository.bound"
    # Repository connection is stored with the secret reference only.
    connection = repo.get_git_connection("forgejo", "gitci-admin/orders-project")
    assert connection["manifestPath"] == "project.yaml"
    assert "credentialsRef" in connection or connection.get("credentials_ref") is None

    # Add a workspace/asset so the exported manifest has real content.
    ws = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "develop", "environment": "develop", "logicalIsolation": True},
    ).json()
    from tests.support import valid_asset

    asset = valid_asset(asset_id="orders-db", workspace_id=ws["id"])
    assert client.post(
        f"/api/v1/workspaces/{ws['id']}/assets",
        headers=auth(tokens["builder"]),
        json=asset,
    ).status_code == 201

    provider.set_ref("forgejo", "gitci-admin/orders-project", "main", "a" * 40)
    provider.set_commit_status("forgejo", "gitci-admin/orders-project", "a" * 40, "pending")
    # Wrong base commit fails closed before any branch/PR write.
    conflict = client.post(
        f"/api/v1/projects/{project['id']}/proposals",
        headers=auth(tokens["builder"]),
        json={
            "title": "Propose orders change",
            "body": "UI-authored change",
            "base": "main",
            "baseCommitSha": "b" * 40,
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "base_commit_changed"
    assert provider.calls and provider.calls[-1]["action"] == "resolve_ref"

    created = client.post(
        f"/api/v1/projects/{project['id']}/proposals",
        headers=auth(tokens["builder"]),
        json={
            "title": "Propose orders change",
            "body": "UI-authored change",
            "branch": "control-plane/orders-change",
            "base": "main",
            "baseCommitSha": "a" * 40,
        },
    )
    assert created.status_code == 201, created.text
    proposal = created.json()
    assert proposal["provider"] == "forgejo"
    assert proposal["repository"] == "gitci-admin/orders-project"
    assert proposal["branch"] == "control-plane/orders-change"
    assert proposal["baseBranch"] == "main"
    assert proposal["baseCommitSha"] == "a" * 40
    assert proposal["commitSha"] == "c" * 40
    assert proposal["pullRequestNumber"] == 7
    assert proposal["pullRequestUrl"].startswith("https://git.example/")
    assert proposal["pipelineStatus"] in ("pending", "unknown")
    assert proposal["drift"]["status"] in ("in-sync", "drifted", "unknown")
    assert len(proposal["drift"]["localHash"]) == 64
    assert any(event["action"] == "git.proposal.created" for event in store.list_recent())
    # No secrets/credentials in proposal or audit.
    assert "secret://" not in json.dumps(proposal)
    assert "secret://" not in json.dumps(store.list_recent())

    # Simulate the committed remote manifest matching local state and CI success.
    proposal_call = [c for c in provider.calls if c["action"] == "create_proposal"][-1]
    assert proposal_call["credentialsRef"] == "secret://control-plane/git/forgejo/token"
    assert all(
        call.get("credentialsRef") == "secret://control-plane/git/forgejo/token"
        for call in provider.calls
    )
    provider.set_manifest(
        "forgejo",
        "gitci-admin/orders-project",
        "a" * 40,
        "project.yaml",
        proposal_call["content"],
    )
    provider.set_commit_status(
        "forgejo", "gitci-admin/orders-project", proposal["commitSha"], "success"
    )
    refreshed = client.get(
        f"/api/v1/projects/{project['id']}/proposals/{proposal['id']}",
        headers=auth(tokens["builder"]),
    )
    assert refreshed.status_code == 200, refreshed.text
    refreshed_body = refreshed.json()
    assert refreshed_body["pipelineStatus"] == "success"
    assert refreshed_body["drift"]["status"] == "in-sync"
    assert any(
        event["action"] == "git.proposal.status_refreshed"
        for event in store.list_recent()
    )
    listed = client.get(
        f"/api/v1/projects/{project['id']}/proposals",
        headers=auth(tokens["viewer"]),
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [proposal["id"]]
    assert client.post(
        f"/api/v1/projects/{project['id']}/proposals",
        headers=auth(tokens["viewer"]),
        json={"title": "not allowed"},
    ).status_code == 403

    # A ui-managed project cannot open Git proposals without a repository;
    # a git-managed project cannot use UI-managed promotion endpoints.
    other = _create_project(client, tokens["builder"], name="no-git-project")
    assert client.post(
        f"/api/v1/projects/{other['id']}/proposals",
        headers=auth(tokens["builder"]),
        json={"title": "No repository"},
    ).status_code == 422
    promotion = client.post(
        f"/api/v1/projects/{project['id']}/promotions",
        headers=auth(tokens["builder"]),
        json={
            "version": "v1",
            "environment": "develop",
            "action": "apply",
            "rationale": "git managed promotion should reject",
        },
    )
    assert promotion.status_code == 409
    assert promotion.json()["error"]["code"] == "git_managed_project"


def test_control_plane_up_seeds_forgejo_provider_secret_reference():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "scripts" / "control-plane-up.sh").read_text()
    assert "GIT_FORGEJO_TOKEN" in script
    assert "control-plane/git/forgejo/token" in script
    assert "bao kv put" in script
