from __future__ import annotations

import base64
import json

import httpx

from control_plane.core.errors import DomainError
from control_plane.delivery.git.provider import HttpGitProviderClient


def _forgejo_transport(requests_seen):
    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append((request.method, request.url.path, dict(request.headers)))
        path = request.url.path
        if request.method == "GET" and path.endswith("/branches/control-plane/proposal"):
            return httpx.Response(404, json={"message": "not found"}, request=request)
        if request.method == "POST" and path.endswith("/branches"):
            return httpx.Response(201, json={"name": "control-plane/proposal"}, request=request)
        if request.method == "GET" and path.endswith("/contents/project.yaml"):
            return httpx.Response(
                200,
                json={"sha": "old-file-sha", "content": "e30="},
                request=request,
            )
        if request.method == "PUT" and path.endswith("/contents/project.yaml"):
            body = json.loads(request.content)
            assert base64.b64decode(body["content"]).decode() == "apiVersion: test\n"
            assert body["sha"] == "old-file-sha"
            return httpx.Response(
                200,
                json={"commit": {"sha": "c" * 40}, "content": {"sha": "new-file-sha"}},
                request=request,
            )
        if request.method == "POST" and path.endswith("/pulls"):
            body = json.loads(request.content)
            assert body["head"] == "control-plane/proposal"
            assert body["base"] == "main"
            return httpx.Response(
                201,
                json={"number": 9, "html_url": "http://forgejo/owner/repo/pulls/9"},
                request=request,
            )
        if request.method == "GET" and path.endswith("/commits/" + "c" * 40 + "/status"):
            return httpx.Response(200, json={"state": "success"}, request=request)
        return httpx.Response(404, request=request)

    return httpx.MockTransport(handler)


def test_forgejo_provider_creates_branch_commit_pr_and_reads_status():
    seen = []
    client = HttpGitProviderClient(
        forgejo_api_url="http://forgejo:3000/api/v1",
        transport=_forgejo_transport(seen),
    )
    result = client.create_proposal(
        "forgejo",
        "owner/repo",
        branch="control-plane/proposal",
        base="main",
        base_commit_sha="a" * 40,
        manifest_path="project.yaml",
        content="apiVersion: test\n",
        title="Propose change",
        body="Reason",
    )
    assert result["commitSha"] == "c" * 40
    assert result["number"] == 9
    assert result["url"].endswith("/pulls/9")
    assert any(method == "POST" and path.endswith("/branches") for method, path, _ in seen)
    assert any(method == "PUT" and path.endswith("/contents/project.yaml") for method, path, _ in seen)
    assert any(method == "POST" and path.endswith("/pulls") for method, path, _ in seen)
    assert client.get_commit_status("forgejo", "owner/repo", "c" * 40) == "success"


def test_forgejo_provider_rejects_existing_branch_without_writes():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and "/branches/" in request.url.path:
            return httpx.Response(200, json={"name": "existing"}, request=request)
        raise AssertionError("unexpected write")

    client = HttpGitProviderClient(
        forgejo_api_url="http://forgejo:3000/api/v1",
        transport=httpx.MockTransport(handler),
    )
    try:
        client.create_proposal(
            "forgejo",
            "owner/repo",
            branch="existing",
            base="main",
            base_commit_sha="a" * 40,
            manifest_path="project.yaml",
            content="x",
            title="t",
            body="b",
        )
    except DomainError as exc:
        assert exc.status_code == 409
        assert exc.code == "branch_exists"
    else:
        raise AssertionError("existing branch was accepted")
