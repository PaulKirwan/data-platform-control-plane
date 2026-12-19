"""Git provider REST adapter for GitHub or similar providers.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC
# @arch-rel: REL-API-GIT-01

Resolves branches/tags to a pinned 40-character commit SHA, fetches project
manifests at that exact commit and opens reviewable pull requests for
canvas-authored changes. Provider tokens come from environment configuration
only and are never stored in manifests, API payloads, responses or error
messages. Errors fail closed.
"""
from __future__ import annotations

import os
import re
import urllib.parse
from pathlib import PurePosixPath
from typing import Any, Mapping, Protocol

import httpx

from ..core.errors import (
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)

COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MAX_MANIFEST_BYTES = 1_000_000
MANIFEST_SUFFIXES = (".json", ".yaml", ".yml")


def validate_manifest_path(path: Any) -> str:
    if not isinstance(path, str) or not path or path != path.strip():
        raise ValidationError(
            "manifestPath must be a non-empty relative path",
            details=[{"path": "manifestPath", "message": "invalid manifest path"}],
        )
    if "\x00" in path or "\\" in path or path.startswith("/") or "//" in path:
        raise ValidationError(
            "manifestPath must be a safe relative POSIX path",
            details=[{"path": "manifestPath", "message": "unsafe manifest path"}],
        )
    if len(path) > 512:
        raise ValidationError("manifestPath is too long")
    candidate = PurePosixPath(path)
    if any(part in ("", ".", "..") for part in candidate.parts):
        raise ValidationError(
            "manifestPath must not contain traversal segments",
            details=[{"path": "manifestPath", "message": "unsafe manifest path"}],
        )
    if candidate.suffix.lower() not in MANIFEST_SUFFIXES:
        raise ValidationError(
            "manifestPath must end with .json, .yaml or .yml",
            details=[{"path": "manifestPath", "message": "unsupported manifest suffix"}],
        )
    return path


def validate_commit_sha(value: Any, *, field: str = "commitSha") -> str:
    if not isinstance(value, str):
        raise ValidationError(
            "commit must be pinned to a 40-character SHA",
            details=[{"path": field, "message": "invalid commit SHA"}],
        )
    normalized = value.strip().lower()
    if not COMMIT_SHA_RE.fullmatch(normalized):
        raise ValidationError(
            "commit must be pinned to a 40-character SHA",
            details=[{"path": field, "message": "invalid commit SHA"}],
        )
    return normalized


class GitProviderClient(Protocol):
    def resolve_ref(self, provider: str, repository: str, ref: str) -> str: ...
    def fetch_manifest(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        manifest_path: str,
    ) -> str: ...
    def open_pull_request(
        self,
        provider: str,
        repository: str,
        *,
        branch: str,
        base: str,
        manifest_path: str,
        content: str,
        title: str,
        body: str,
    ) -> dict[str, Any]: ...


class HttpGitProviderClient:
    def __init__(
        self,
        *,
        github_api_url: str = "https://api.github.com",
        gitlab_api_url: str = "https://gitlab.com/api/v4",
        generic_api_url: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
        secret_broker: object | None = None,
    ) -> None:
        self.api_urls = {
            "github": github_api_url,
            "gitlab": gitlab_api_url,
            "generic": generic_api_url,
        }
        self.transport = transport
        self.timeout = timeout
        self.secret_broker = secret_broker

    def _token(self, provider: str) -> str:
        if self.secret_broker is not None:
            return self.secret_broker.resolve(
                f"secret://control-plane/git/{provider}/token"
            )
        return os.environ.get(f"GIT_{provider.upper()}_TOKEN", "")

    def _base_url(self, provider: str) -> str:
        base = (self.api_urls.get(provider) or "").rstrip("/")
        if not base:
            raise ServiceUnavailableError(
                f"git provider {provider!r} is not configured",
                code="git_provider_unavailable",
            )
        return base

    def _request(
        self,
        provider: str,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        accept: str | None = None,
    ) -> httpx.Response:
        headers: dict[str, str] = {"Accept": accept or "application/json"}
        token = self._token(provider)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with httpx.Client(
                base_url=self._base_url(provider),
                headers=headers,
                timeout=self.timeout,
                transport=self.transport,
            ) as client:
                response = client.request(
                    method, path, params=params, json=json_body
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "git provider unavailable", code="git_provider_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "git provider unavailable", code="git_provider_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "git provider rejected control-plane credentials",
                code="git_provider_unavailable",
            )
        if response.status_code == 404:
            raise NotFoundError("git provider resource not found")
        if response.status_code >= 400:
            raise DomainError(
                502,
                "git_provider_error",
                f"git provider returned HTTP {response.status_code}",
            )
        return response

    def resolve_ref(self, provider: str, repository: str, ref: str) -> str:
        if not repository or not ref:
            raise ValidationError("repository and ref are required")
        if provider == "gitlab":
            project = urllib.parse.quote(repository, safe="")
            ref_quoted = urllib.parse.quote(ref, safe="")
            response = self._request(
                provider,
                "GET",
                f"/projects/{project}/repository/commits/{ref_quoted}",
            )
        else:
            repo_quoted = urllib.parse.quote(repository, safe="/")
            ref_quoted = urllib.parse.quote(ref, safe="")
            response = self._request(
                provider,
                "GET",
                f"/repos/{repo_quoted}/commits/{ref_quoted}",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise DomainError(
                502, "git_provider_error", "git provider returned invalid JSON"
            ) from exc
        raw_sha = (
            payload.get("sha") if isinstance(payload, dict) else None
        ) or (payload.get("id") if isinstance(payload, dict) else None)
        return validate_commit_sha(raw_sha, field="ref")

    def fetch_manifest(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        manifest_path: str,
    ) -> str:
        path = validate_manifest_path(manifest_path)
        commit = validate_commit_sha(commit_sha)
        if provider == "gitlab":
            project = urllib.parse.quote(repository, safe="")
            file_path = urllib.parse.quote(path, safe="")
            response = self._request(
                provider,
                "GET",
                f"/projects/{project}/repository/files/{file_path}/raw",
                params={"ref": commit},
                accept="text/plain",
            )
        else:
            repo_quoted = urllib.parse.quote(repository, safe="/")
            file_path = urllib.parse.quote(path, safe="/")
            response = self._request(
                provider,
                "GET",
                f"/repos/{repo_quoted}/contents/{file_path}",
                params={"ref": commit},
                accept="application/vnd.github.raw+json",
            )
        if len(response.content) > MAX_MANIFEST_BYTES:
            raise ValidationError("manifest exceeds maximum allowed size")
        try:
            return response.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError("manifest is not valid UTF-8") from exc

    def open_pull_request(
        self,
        provider: str,
        repository: str,
        *,
        branch: str,
        base: str,
        manifest_path: str,
        content: str,
        title: str,
        body: str,
    ) -> dict[str, Any]:
        path = validate_manifest_path(manifest_path)
        if not branch or not base or not title:
            raise ValidationError("branch, base and title are required")
        if provider == "gitlab":
            project = urllib.parse.quote(repository, safe="")
            response = self._request(
                provider,
                "POST",
                f"/projects/{project}/merge_requests",
                json_body={
                    "source_branch": branch,
                    "target_branch": base,
                    "title": title,
                    "description": body,
                },
            )
            number_key = "iid"
            url_key = "web_url"
        else:
            repo_quoted = urllib.parse.quote(repository, safe="/")
            response = self._request(
                provider,
                "POST",
                f"/repos/{repo_quoted}/pulls",
                json_body={
                    "title": title,
                    "body": body,
                    "head": branch,
                    "base": base,
                },
            )
            number_key = "number"
            url_key = "html_url"
        try:
            payload = response.json()
        except ValueError as exc:
            raise DomainError(
                502, "git_provider_error", "git provider returned invalid JSON"
            ) from exc
        if not isinstance(payload, dict):
            raise DomainError(
                502, "git_provider_error", "git provider returned invalid response"
            )
        return {
            "provider": provider,
            "repository": repository,
            "branch": branch,
            "base": base,
            "manifestPath": path,
            "title": title,
            "number": payload.get(number_key),
            "url": payload.get(url_key),
        }
