from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
import yaml

from control_plane.observability.audit import AuditRecorder, MemoryAuditStore
from control_plane.governance.contracts.validator import ContractValidator
from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.git.provider import HttpGitProviderClient
from control_plane.delivery.git.sync import GitSyncService, validate_manifest_path
from control_plane.identity.oidc import Principal
from control_plane.identity.profiles import load_profile_registry
from control_plane.identity.rbac import Authorizer
from tests.git_fake import GitProviderFake
from tests.support import valid_asset, valid_manifest


def builder_principal() -> Principal:
    return Principal(
        subject="builder-user",
        kind="user",
        display_name="Builder",
        groups=frozenset({"product-builders"}),
        audiences=frozenset({"control-plane"}),
    )


def make_service(repo, provider: GitProviderFake, secret: str = "test-webhook-secret"):
    store = MemoryAuditStore()
    audit = AuditRecorder(
        store,
        service="control-plane-api",
        environment="test",
        clock=lambda: "2026-12-19T12:00:00Z",
    )
    authorizer = Authorizer(load_profile_registry())
    service = GitSyncService(
        repo,
        provider,
        ContractValidator(),
        audit,
        authorizer=authorizer,
        webhook_secret=secret,
        service="control-plane-api",
        environment="test",
    )
    return service, store


def signed_headers(
    body: bytes,
    *,
    secret: str = "test-webhook-secret",
    event: str = "push",
    delivery: str = "delivery-1",
) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {
        "X-Hub-Signature-256": f"sha256={digest}",
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery,
    }


def test_sync_project_imports_manifest_at_pinned_commit_and_is_idempotent(repo):
    provider = GitProviderFake()
    commit_one = "a" * 40
    provider.set_ref("github", "org/orders", "main", commit_one)
    provider.set_manifest(
        "github",
        "org/orders",
        commit_one,
        "control-plane/project.yaml",
        yaml.safe_dump(valid_manifest(), sort_keys=False),
    )
    service, store = make_service(repo, provider)
    principal = builder_principal()
    first = service.sync_project(
        principal,
        {
            "provider": "github",
            "repository": "org/orders",
            "ref": "main",
            "manifestPath": "control-plane/project.yaml",
            "action": "sync",
            "rationale": "initial import",
        },
        correlation_id="corr-sync-1",
    )
    assert first["status"] == "synced"
    assert first["commitSha"] == commit_one
    assert first["projectId"].startswith("proj-")
    assert first["manifestPath"] == "control-plane/project.yaml"
    assert provider.calls[0] == {
        "action": "resolve_ref",
        "provider": "github",
        "repository": "org/orders",
        "ref": "main",
    }
    assert provider.calls[1]["commitSha"] == commit_one
    assets = repo.list_all_assets()
    assert {item["id"] for item in assets} == {"raw-trips", "orders-db"}
    assert all(item["provenance"]["commitSha"] == commit_one for item in assets)
    assert all(item["provenance"]["repository"] == "org/orders" for item in assets)
    synced_event = [
        e for e in store.list_recent() if e["action"] == "git.project.synced"
    ][0]
    assert synced_event["correlation_id"] == "corr-sync-1"
    assert synced_event["metadata"]["commitSha"] == commit_one
    assert synced_event["metadata"]["syncId"] == first["id"]
    assert synced_event["initiator"] == {"subject": "builder-user", "kind": "user"}

    # Re-sync at a new commit updates provenance and keeps stable project/workspace ids.
    commit_two = "b" * 40
    provider.set_ref("github", "org/orders", "main", commit_two)
    provider.set_manifest(
        "github",
        "org/orders",
        commit_two,
        "control-plane/project.yaml",
        yaml.safe_dump(valid_manifest(), sort_keys=False),
    )
    second = service.sync_project(
        principal,
        {
            "provider": "github",
            "repository": "org/orders",
            "ref": "main",
            "manifestPath": "control-plane/project.yaml",
            "action": "sync",
        },
    )
    assert second["projectId"] == first["projectId"]
    assert second["commitSha"] == commit_two
    assert {item["provenance"]["commitSha"] for item in repo.list_all_assets()} == {
        commit_two
    }


def test_sync_plan_creates_queued_deployment_for_first_workspace(repo):
    provider = GitProviderFake()
    commit = "c" * 40
    provider.set_ref("github", "org/orders", "main", commit)
    provider.set_manifest(
        "github",
        "org/orders",
        commit,
        "control-plane/project.yaml",
        yaml.safe_dump(valid_manifest(), sort_keys=False),
    )
    service, _store = make_service(repo, provider)
    result = service.sync_project(
        builder_principal(),
        {
            "provider": "github",
            "repository": "org/orders",
            "ref": "main",
            "manifestPath": "control-plane/project.yaml",
            "action": "plan",
        },
    )
    assert result["status"] == "planned"
    assert result["deploymentId"].startswith("dep-")
    deployment = repo.get_deployment(result["deploymentId"])
    assert deployment["action"] == "plan"
    assert deployment["status"] == "queued"
    assert deployment["sourceCommit"] == commit


def test_sync_rejects_bad_paths_secret_fields_dangling_links_and_invalid_commits(
    repo,
):
    provider = GitProviderFake()
    service, store = make_service(repo, provider)
    principal = builder_principal()
    with pytest.raises(ValidationError):
        service.sync_project(
            principal,
            {
                "provider": "github",
                "repository": "org/orders",
                "ref": "main",
                "manifestPath": "../secrets.yaml",
                "action": "sync",
            },
        )
    with pytest.raises(ValidationError):
        service.sync_project(
            principal,
            {
                "provider": "github",
                "repository": "org/orders",
                "ref": "main",
                "manifestPath": "control-plane/project.yaml",
                "action": "sync",
                "token": "must-not-be-accepted",
            },
        )
    for bad in ["/etc/passwd", "control-plane/../secret.yaml", "a\\b.yaml", ""]:
        with pytest.raises(ValidationError):
            validate_manifest_path(bad)

    # Secret-like inline field is rejected before import.
    commit = "d" * 40
    provider.set_ref("github", "org/orders", "main", commit)
    secret_manifest = valid_manifest()
    secret_manifest["spec"]["workspaces"][0]["assets"][0]["configuration"][
        "client_secret"
    ] = "super-secret"
    provider.set_manifest(
        "github",
        "org/orders",
        commit,
        "control-plane/project.yaml",
        yaml.safe_dump(secret_manifest),
    )
    with pytest.raises(DomainError) as exc:
        service.sync_project(
            principal,
            {
                "provider": "github",
                "repository": "org/orders",
                "ref": "main",
                "manifestPath": "control-plane/project.yaml",
                "action": "sync",
            },
        )
    assert exc.value.status_code == 422
    assert repo.list_projects() == []
    failed_event = [
        e for e in store.list_recent() if e["action"] == "git.project.sync_failed"
    ][-1]
    assert failed_event["outcome"] == "failed"
    assert "super-secret" not in json.dumps(failed_event)

    # Dangling link rejected.
    dangling = valid_manifest()
    dangling["spec"]["workspaces"][0]["assets"][1]["links"] = [
        {"role": "source", "targetAssetId": "missing"}
    ]
    provider.set_manifest(
        "github",
        "org/orders",
        commit,
        "control-plane/project.yaml",
        yaml.safe_dump(dangling),
    )
    with pytest.raises(DomainError) as dangling_exc:
        service.sync_project(
            principal,
            {
                "provider": "github",
                "repository": "org/orders",
                "ref": "main",
                "manifestPath": "control-plane/project.yaml",
                "action": "sync",
            },
        )
    assert dangling_exc.value.status_code == 422
    assert repo.list_projects() == []

    # Provider returning a non-pinned/bogus commit is rejected.
    provider.set_ref("github", "org/orders", "main", "not-a-commit-sha")
    provider.set_manifest(
        "github",
        "org/orders",
        "not-a-commit-sha",
        "control-plane/project.yaml",
        yaml.safe_dump(valid_manifest()),
    )
    with pytest.raises(DomainError):
        service.sync_project(
            principal,
            {
                "provider": "github",
                "repository": "org/orders",
                "ref": "main",
                "manifestPath": "control-plane/project.yaml",
                "action": "sync",
            },
        )
    assert repo.list_projects() == []


def test_signed_webhook_enqueues_pinned_sync_and_rejects_replay_and_bad_signature(
    repo,
):
    provider = GitProviderFake()
    service, store = make_service(repo, provider)
    repo.create_git_connection(
        {
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "credentialsRef": "secret://git/github",
            "defaultBranch": "main",
        }
    )
    payload = {
        "ref": "refs/heads/main",
        "after": "e" * 40,
        "repository": {"full_name": "org/orders"},
    }
    body = json.dumps(payload).encode()
    headers = signed_headers(body, delivery="delivery-1")

    with pytest.raises(DomainError) as missing:
        service.process_webhook("github", body, {"X-GitHub-Event": "push"})
    assert missing.value.status_code == 401
    bad_headers = dict(headers)
    bad_headers["X-Hub-Signature-256"] = "sha256=" + "0" * 64
    with pytest.raises(DomainError) as bad:
        service.process_webhook("github", body, bad_headers)
    assert bad.value.status_code == 401

    accepted = service.process_webhook("github", body, headers)
    assert accepted["status"] == "queued"
    sync = repo.get_git_sync(accepted["sync"]["id"])
    assert sync["status"] == "queued"
    assert sync["commitSha"] == "e" * 40
    assert sync["manifestPath"] == "control-plane/project.yaml"
    assert sync["action"] == "sync"
    delivery = repo.get_webhook_delivery("github", "delivery-1")
    assert delivery["syncId"] == sync["id"]
    assert delivery["status"] == "accepted"
    event = [
        e for e in store.list_recent() if e["action"] == "git.webhook.accepted"
    ][-1]
    assert event["initiator"]["subject"] == "git-github"
    assert event["initiator"]["kind"] == "service_principal"
    assert event["metadata"]["deliveryId"] == "delivery-1"
    assert event["metadata"]["commitSha"] == "e" * 40
    # Webhook only enqueues; it must not fetch or import the manifest.
    assert provider.calls == []

    with pytest.raises(DomainError) as replay:
        service.process_webhook("github", body, headers)
    assert replay.value.status_code == 403
    assert replay.value.code == "webhook_replay"

    # Same event with a new delivery id is accepted as a new delivery.
    replay_new = service.process_webhook(
        "github", body, signed_headers(body, delivery="delivery-2")
    )
    assert replay_new["sync"]["id"] != sync["id"]

    # Unsigned/unconfigured or unsupported repository events are rejected.
    unconfigured = {
        "ref": "refs/heads/main",
        "after": "f" * 40,
        "repository": {"full_name": "org/other"},
    }
    unconfigured_body = json.dumps(unconfigured).encode()
    with pytest.raises(DomainError) as unconfigured_exc:
        service.process_webhook(
            "github",
            unconfigured_body,
            signed_headers(unconfigured_body, delivery="delivery-3"),
        )
    assert unconfigured_exc.value.status_code >= 400
    service_no_secret, _ = make_service(repo, provider, secret="")
    with pytest.raises(DomainError) as no_secret:
        service_no_secret.process_webhook("github", body, headers)
    assert no_secret.value.status_code == 503


def test_canvas_pr_exports_valid_manifest_and_audits(repo):
    manifest = valid_manifest()
    repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "a" * 40,
        },
    )
    project = repo.list_projects()[0]
    provider = GitProviderFake()
    service, store = make_service(repo, provider)
    result = service.open_canvas_pull_request(
        builder_principal(),
        project["id"],
        branch="canvas/orders-update",
        title="Update orders workspace",
        body="Generated from the control-plane canvas",
        correlation_id="corr-canvas-pr",
    )
    assert result["number"] == 1
    assert provider.calls[-1]["action"] == "open_pull_request"
    call = provider.calls[-1]
    assert call["repository"] == "org/orders"
    assert call["branch"] == "canvas/orders-update"
    assert call["base"] == "main" or call["base"]
    exported = yaml.safe_load(call["content"])
    ContractValidator().validate_project_manifest(exported)
    assert {a["id"] for a in exported["spec"]["workspaces"][0]["assets"]} == {
        "raw-trips",
        "orders-db",
    }
    assert all(
        a["workspaceId"] == "production"
        for a in exported["spec"]["workspaces"][0]["assets"]
    )
    event = [
        e for e in store.list_recent() if e["action"] == "git.project.canvas_pr_opened"
    ][-1]
    assert event["correlation_id"] == "corr-canvas-pr"
    assert event["metadata"]["branch"] == "canvas/orders-update"
    assert event["metadata"]["pullRequestNumber"] == 1


def test_http_git_provider_resolves_and_fetches_without_leaking_token(monkeypatch):
    monkeypatch.setenv("GIT_GITHUB_TOKEN", "ghp_secret_token_value")
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert request.headers["authorization"] == "Bearer ghp_secret_token_value"
        if request.url.path == "/repos/org/orders/commits/main":
            return httpx.Response(200, json={"sha": "a" * 40})
        if request.url.path == "/repos/org/orders/contents/control-plane/project.yaml":
            assert request.url.params["ref"] == "a" * 40
            return httpx.Response(200, text="kind: Project\n")
        return httpx.Response(404, json={"message": "not found"})

    client = HttpGitProviderClient(
        github_api_url="https://git.test",
        gitlab_api_url="https://gitlab.test",
        generic_api_url="https://generic.test",
        transport=httpx.MockTransport(handler),
    )
    commit = client.resolve_ref("github", "org/orders", "main")
    assert commit == "a" * 40
    manifest = client.fetch_manifest(
        "github",
        "org/orders",
        commit,
        "control-plane/project.yaml",
    )
    assert "kind: Project" in manifest
    assert len(captured) == 2

    with pytest.raises(DomainError) as not_found:
        client.fetch_manifest(
            "github", "org/orders", commit, "control-plane/missing.yaml"
        )
    assert not_found.value.status_code == 404
    assert "ghp_secret_token_value" not in not_found.value.detail


def test_sync_rejects_unknown_project_or_service_principal_profile(repo):
    provider = GitProviderFake()
    commit = "a" * 40
    manifest = valid_manifest()
    manifest["spec"]["projectProfile"] = "missing-profile"
    provider.set_ref("github", "org/orders", "main", commit)
    provider.set_manifest(
        "github",
        "org/orders",
        commit,
        "control-plane/project.yaml",
        yaml.safe_dump(manifest, sort_keys=False),
    )
    service, _store = make_service(repo, provider)
    with pytest.raises(DomainError) as exc:
        service.sync_project(
            builder_principal(),
            {
                "provider": "github",
                "repository": "org/orders",
                "ref": "main",
                "manifestPath": "control-plane/project.yaml",
                "action": "sync",
            },
        )
    assert exc.value.status_code == 422
    assert repo.list_projects() == []
