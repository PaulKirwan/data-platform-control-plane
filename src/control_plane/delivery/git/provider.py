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

from ...core.errors import (
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from ...secrets.broker import validate_secret_reference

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
    def resolve_ref(
        self,
        provider: str,
        repository: str,
        ref: str,
        *,
        credentials_ref: str | None = None,
    ) -> str: ...
    def fetch_manifest(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        manifest_path: str,
        *,
        credentials_ref: str | None = None,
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
        credentials_ref: str | None = None,
    ) -> dict[str, Any]: ...


class HttpGitProviderClient:
    def __init__(
        self,
        *,
        github_api_url: str = "https://api.github.com",
        gitlab_api_url: str = "https://gitlab.com/api/v4",
        generic_api_url: str = "",
        forgejo_api_url: str = "",
        gitea_api_url: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
        secret_broker: object | None = None,
    ) -> None:
        self.api_urls = {
            "github": github_api_url,
            "gitlab": gitlab_api_url,
            "generic": generic_api_url,
            "forgejo": forgejo_api_url,
            "gitea": gitea_api_url,
        }
        self.transport = transport
        self.timeout = timeout
        self.secret_broker = secret_broker

    def _token(self, provider: str, credentials_ref: str | None = None) -> str:
        ref = None
        if credentials_ref is not None:
            ref = validate_secret_reference(credentials_ref)
        elif self.secret_broker is not None:
            ref = f"secret://control-plane/git/{provider}/token"
        if ref is not None:
            if self.secret_broker is None:
                raise ServiceUnavailableError(
                    "git provider credentials require a secret broker",
                    code="secret_unavailable",
                )
            return self.secret_broker.resolve(ref)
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
        credentials_ref: str | None = None,
    ) -> httpx.Response:
        headers: dict[str, str] = {"Accept": accept or "application/json"}
        token = self._token(provider, credentials_ref)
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

    def resolve_ref(
        self,
        provider: str,
        repository: str,
        ref: str,
        *,
        credentials_ref: str | None = None,
    ) -> str:
        if not repository or not ref:
            raise ValidationError("repository and ref are required")
        if provider == "gitlab":
            project = urllib.parse.quote(repository, safe="")
            ref_quoted = urllib.parse.quote(ref, safe="")
            response = self._request(
                provider,
                "GET",
                f"/projects/{project}/repository/commits/{ref_quoted}",
                    credentials_ref=credentials_ref,
            )
        elif provider in ("forgejo", "gitea"):
            repo_quoted = urllib.parse.quote(repository, safe="/")
            if COMMIT_SHA_RE.fullmatch(ref.strip().lower()):
                response = self._request(
                    provider,
                    "GET",
                    f"/repos/{repo_quoted}/git/commits/{ref.strip().lower()}",
                    credentials_ref=credentials_ref,
                )
            else:
                ref_quoted = urllib.parse.quote(ref, safe="/")
                try:
                    response = self._request(
                        provider,
                        "GET",
                        f"/repos/{repo_quoted}/branches/{ref_quoted}",
                    credentials_ref=credentials_ref,
                    )
                except NotFoundError:
                    response = self._request(
                        provider,
                        "GET",
                        f"/repos/{repo_quoted}/tags/{ref_quoted}",
                    credentials_ref=credentials_ref,
                    )
        else:
            repo_quoted = urllib.parse.quote(repository, safe="/")
            ref_quoted = urllib.parse.quote(ref, safe="")
            response = self._request(
                provider,
                "GET",
                f"/repos/{repo_quoted}/commits/{ref_quoted}",
                    credentials_ref=credentials_ref,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise DomainError(
                502, "git_provider_error", "git provider returned invalid JSON"
            ) from exc
        raw_sha = None
        if isinstance(payload, dict):
            raw_sha = payload.get("sha") or payload.get("id")
            commit = payload.get("commit")
            if not raw_sha and isinstance(commit, dict):
                raw_sha = commit.get("id") or commit.get("sha")
        return validate_commit_sha(raw_sha, field="ref")

    def fetch_manifest(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        manifest_path: str,
        *,
        credentials_ref: str | None = None,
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
                    credentials_ref=credentials_ref,
            )
        elif provider in ("forgejo", "gitea"):
            repo_quoted = urllib.parse.quote(repository, safe="/")
            file_path = urllib.parse.quote(path, safe="/")
            response = self._request(
                provider,
                "GET",
                f"/repos/{repo_quoted}/raw/{file_path}",
                params={"ref": commit},
                accept="text/plain",
                    credentials_ref=credentials_ref,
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
                    credentials_ref=credentials_ref,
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
        credentials_ref: str | None = None,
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
                    credentials_ref=credentials_ref,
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
                    credentials_ref=credentials_ref,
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

    @staticmethod
    def _encode_content(content: str) -> str:
        import base64

        return base64.b64encode(content.encode("utf-8")).decode("ascii")

    def create_proposal(
        self,
        provider: str,
        repository: str,
        *,
        branch: str,
        base: str,
        base_commit_sha: str,
        manifest_path: str,
        content: str,
        title: str,
        body: str,
        credentials_ref: str | None = None,
    ) -> dict[str, Any]:
        path = validate_manifest_path(manifest_path)
        base_sha = validate_commit_sha(base_commit_sha, field="baseCommitSha")
        if not branch or not base or not title:
            raise ValidationError("branch, base and title are required")
        encoded = self._encode_content(content)
        if provider in ("forgejo", "gitea"):
            repo_quoted = urllib.parse.quote(repository, safe="/")
            branch_quoted = urllib.parse.quote(branch, safe="")
            try:
                self._request(
                    provider, "GET", f"/repos/{repo_quoted}/branches/{branch_quoted}",
                    credentials_ref=credentials_ref,
                )
            except NotFoundError:
                pass
            else:
                raise DomainError(
                    409,
                    "branch_exists",
                    f"branch {branch!r} already exists on the project repository",
                )
            try:
                self._request(
                    provider,
                    "POST",
                    f"/repos/{repo_quoted}/branches",
                    json_body={
                        "new_branch_name": branch,
                        "old_branch_name": base,
                    },
                    credentials_ref=credentials_ref,
                )
            except DomainError as exc:
                if exc.status_code == 409 or exc.code == "git_provider_error":
                    raise DomainError(
                        409,
                        "branch_exists",
                        f"branch {branch!r} could not be created from {base!r}",
                    ) from exc
                raise
            file_quoted = urllib.parse.quote(path, safe="/")
            existing_sha: str | None = None
            try:
                existing = self._request(
                    provider,
                    "GET",
                    f"/repos/{repo_quoted}/contents/{file_quoted}",
                    params={"ref": base},
                    credentials_ref=credentials_ref,
                )
                existing_payload = existing.json()
                if isinstance(existing_payload, Mapping):
                    existing_sha = existing_payload.get("sha") or None
            except (NotFoundError, ValueError):
                existing_sha = None
            body_json: dict[str, Any] = {
                "content": encoded,
                "message": title,
                "branch": branch,
            }
            if existing_sha:
                body_json["sha"] = existing_sha
                contents_response = self._request(
                    provider,
                    "PUT",
                    f"/repos/{repo_quoted}/contents/{file_quoted}",
                    json_body=body_json,
                    credentials_ref=credentials_ref,
                )
            else:
                contents_response = self._request(
                    provider,
                    "POST",
                    f"/repos/{repo_quoted}/contents/{file_quoted}",
                    json_body=body_json,
                    credentials_ref=credentials_ref,
                )
            try:
                contents_payload = contents_response.json()
            except ValueError as exc:
                raise DomainError(
                    502, "git_provider_error", "git provider returned invalid JSON"
                ) from exc
            commit_sha = None
            if isinstance(contents_payload, Mapping):
                commit_payload = contents_payload.get("commit")
                if isinstance(commit_payload, Mapping):
                    commit_sha = commit_payload.get("sha") or commit_payload.get("id")
                if not commit_sha:
                    commit_sha = contents_payload.get("sha")
            if not isinstance(commit_sha, str) or not COMMIT_SHA_RE.fullmatch(commit_sha.lower()):
                raise DomainError(
                    502,
                    "git_provider_error",
                    "git provider did not return the proposal commit SHA",
                )
            pr_response = self._request(
                provider,
                "POST",
                f"/repos/{repo_quoted}/pulls",
                json_body={
                    "title": title,
                    "body": body,
                    "head": branch,
                    "base": base,
                },
                    credentials_ref=credentials_ref,
            )
            try:
                pr_payload = pr_response.json()
            except ValueError as exc:
                raise DomainError(
                    502, "git_provider_error", "git provider returned invalid JSON"
                ) from exc
            if not isinstance(pr_payload, Mapping):
                raise DomainError(
                    502, "git_provider_error", "git provider returned invalid response"
                )
            return {
                "provider": provider,
                "repository": repository,
                "branch": branch,
                "base": base,
                "baseCommitSha": base_sha,
                "commitSha": commit_sha.lower(),
                "manifestPath": path,
                "title": title,
                "number": pr_payload.get("number"),
                "url": pr_payload.get("html_url") or pr_payload.get("url"),
            }
        if provider == "github":
            repo_quoted = urllib.parse.quote(repository, safe="/")
            branch_quoted = urllib.parse.quote(branch, safe="")
            try:
                self._request(
                    provider, "GET", f"/repos/{repo_quoted}/branches/{branch_quoted}",
                    credentials_ref=credentials_ref,
                )
            except NotFoundError:
                pass
            else:
                raise DomainError(409, "branch_exists", f"branch {branch!r} exists")
            self._request(
                provider,
                "POST",
                f"/repos/{repo_quoted}/git/refs",
                json_body={"ref": f"refs/heads/{branch}", "sha": base_sha},
                    credentials_ref=credentials_ref,
            )
            file_quoted = urllib.parse.quote(path, safe="/")
            existing_sha = None
            try:
                existing = self._request(
                    provider,
                    "GET",
                    f"/repos/{repo_quoted}/contents/{file_quoted}",
                    params={"ref": base},
                    credentials_ref=credentials_ref,
                )
                payload = existing.json()
                if isinstance(payload, Mapping):
                    existing_sha = payload.get("sha") or None
            except (NotFoundError, ValueError):
                existing_sha = None
            body_json = {"content": encoded, "message": title, "branch": branch}
            if existing_sha:
                body_json["sha"] = existing_sha
                response = self._request(
                    provider,
                    "PUT",
                    f"/repos/{repo_quoted}/contents/{file_quoted}",
                    json_body=body_json,
                    credentials_ref=credentials_ref,
                )
            else:
                response = self._request(
                    provider,
                    "POST",
                    f"/repos/{repo_quoted}/contents/{file_quoted}",
                    json_body=body_json,
                    credentials_ref=credentials_ref,
                )
            payload = response.json()
            commit_sha = (
                ((payload.get("commit") or {}).get("sha") if isinstance(payload, Mapping) else None)
            )
            if not isinstance(commit_sha, str) or not COMMIT_SHA_RE.fullmatch(commit_sha.lower()):
                raise DomainError(
                    502, "git_provider_error", "git provider did not return commit SHA"
                )
            pr = self._request(
                provider,
                "POST",
                f"/repos/{repo_quoted}/pulls",
                json_body={"title": title, "body": body, "head": branch, "base": base},
                    credentials_ref=credentials_ref,
            ).json()
            return {
                "provider": provider,
                "repository": repository,
                "branch": branch,
                "base": base,
                "baseCommitSha": base_sha,
                "commitSha": commit_sha.lower(),
                "manifestPath": path,
                "title": title,
                "number": pr.get("number"),
                "url": pr.get("html_url"),
            }
        if provider == "gitlab":
            project = urllib.parse.quote(repository, safe="")
            commits_payload = self._request(
                provider,
                "POST",
                f"/projects/{project}/repository/commits",
                json_body={
                    "branch": branch,
                    "start_sha": base_sha,
                    "commit_message": title,
                    "actions": [
                        {
                            "action": "update",
                            "file_path": path,
                            "content": content,
                        }
                    ],
                },
                    credentials_ref=credentials_ref,
            ).json()
            commit_sha = commits_payload.get("id") or commits_payload.get("short_id")
            if not isinstance(commit_sha, str) or not COMMIT_SHA_RE.fullmatch(commit_sha.lower()):
                raise DomainError(
                    502, "git_provider_error", "git provider did not return commit SHA"
                )
            mr = self._request(
                provider,
                "POST",
                f"/projects/{project}/merge_requests",
                json_body={
                    "source_branch": branch,
                    "target_branch": base,
                    "title": title,
                    "description": body,
                },
                    credentials_ref=credentials_ref,
            ).json()
            return {
                "provider": provider,
                "repository": repository,
                "branch": branch,
                "base": base,
                "baseCommitSha": base_sha,
                "commitSha": commit_sha.lower(),
                "manifestPath": path,
                "title": title,
                "number": mr.get("iid"),
                "url": mr.get("web_url"),
            }
        raise ValidationError(
            f"git provider {provider!r} does not support branch/commit proposals"
        )

    def get_commit_status(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        *,
        credentials_ref: str | None = None,
    ) -> str:
        commit = validate_commit_sha(commit_sha)
        if not repository:
            raise ValidationError("repository is required")
        try:
            if provider == "gitlab":
                project = urllib.parse.quote(repository, safe="")
                payload = self._request(
                    provider,
                    "GET",
                    f"/projects/{project}/repository/commits/{commit}/statuses",
                    credentials_ref=credentials_ref,
                ).json()
                states = [
                    str(item.get("status", "")).lower()
                    for item in payload
                    if isinstance(item, Mapping)
                ] if isinstance(payload, list) else []
                if not states:
                    return "unknown"
                if any(state in ("failed", "failure", "canceled") for state in states):
                    return "failure"
                if all(state == "success" for state in states):
                    return "success"
                return "pending"
            repo_quoted = urllib.parse.quote(repository, safe="/")
            payload = self._request(
                provider,
                "GET",
                f"/repos/{repo_quoted}/commits/{commit}/status",
                    credentials_ref=credentials_ref,
            ).json()
            if not isinstance(payload, Mapping):
                return "unknown"
            state = str(payload.get("state") or payload.get("status") or "").lower()
            if state in ("success", "failure", "error", "pending"):
                return "failure" if state == "error" else state
            return "unknown"
        except (NotFoundError, DomainError, ValueError):
            return "unknown"
