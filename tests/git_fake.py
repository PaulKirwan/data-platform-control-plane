"""In-memory Git provider stub for manifest-sync tests."""
from __future__ import annotations

from typing import Any


class GitProviderFake:
    def __init__(self) -> None:
        self.refs: dict[tuple[str, str, str], str] = {}
        self.manifests: dict[tuple[str, str, str, str], str] = {}
        self.calls: list[dict[str, Any]] = []
        self.fail_next: Exception | None = None
        self.pull_requests: list[dict[str, Any]] = []

    def set_ref(self, provider: str, repository: str, ref: str, commit: str) -> None:
        self.refs[(provider, repository, ref)] = commit

    def set_manifest(
        self,
        provider: str,
        repository: str,
        commit: str,
        manifest_path: str,
        content: str,
    ) -> None:
        self.manifests[(provider, repository, commit, manifest_path)] = content

    def resolve_ref(
        self,
        provider: str,
        repository: str,
        ref: str,
        *,
        credentials_ref: str | None = None,
    ) -> str:
        call = {
            "action": "resolve_ref",
            "provider": provider,
            "repository": repository,
            "ref": ref,
        }
        if credentials_ref is not None:
            call["credentialsRef"] = credentials_ref
        self.calls.append(call)
        if self.fail_next is not None:
            exc = self.fail_next
            self.fail_next = None
            raise exc
        return self.refs[(provider, repository, ref)]

    def fetch_manifest(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        manifest_path: str,
        *,
        credentials_ref: str | None = None,
    ) -> str:
        call = {
            "action": "fetch_manifest",
            "provider": provider,
            "repository": repository,
            "commitSha": commit_sha,
            "manifestPath": manifest_path,
        }
        if credentials_ref is not None:
            call["credentialsRef"] = credentials_ref
        self.calls.append(call)
        return self.manifests[(provider, repository, commit_sha, manifest_path)]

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
        record = {
                "action": "open_pull_request",
                "provider": provider,
                "repository": repository,
                "branch": branch,
                "base": base,
                "manifestPath": manifest_path,
                "content": content,
                "title": title,
                "body": body,
            }
        if credentials_ref is not None:
            record["credentialsRef"] = credentials_ref
        self.calls.append(record)
        result = {
            "provider": provider,
            "repository": repository,
            "branch": branch,
            "base": base,
            "manifestPath": manifest_path,
            "title": title,
            "number": 1,
            "url": f"https://git.example/{repository}/pull/1",
        }
        self.pull_requests.append(result)
        return result

    def set_commit_status(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        status: str,
    ) -> None:
        if not hasattr(self, "commit_statuses"):
            self.commit_statuses = {}
        self.commit_statuses[(provider, repository, commit_sha)] = status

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
        record = {
                "action": "create_proposal",
                "provider": provider,
                "repository": repository,
                "branch": branch,
                "base": base,
                "baseCommitSha": base_commit_sha,
                "manifestPath": manifest_path,
                "content": content,
                "title": title,
                "body": body,
            }
        if credentials_ref is not None:
            record["credentialsRef"] = credentials_ref
        self.calls.append(record)
        if self.fail_next is not None:
            exc = self.fail_next
            self.fail_next = None
            raise exc
        return {
            "provider": provider,
            "repository": repository,
            "branch": branch,
            "base": base,
            "baseCommitSha": base_commit_sha,
            "commitSha": "c" * 40,
            "manifestPath": manifest_path,
            "title": title,
            "number": 7,
            "url": f"https://git.example/{repository}/pull/7",
        }

    def get_commit_status(
        self,
        provider: str,
        repository: str,
        commit_sha: str,
        *,
        credentials_ref: str | None = None,
    ) -> str:
        call = {
            "action": "get_commit_status",
            "provider": provider,
            "repository": repository,
            "commitSha": commit_sha,
        }
        if credentials_ref is not None:
            call["credentialsRef"] = credentials_ref
        self.calls.append(call)
        statuses = getattr(self, "commit_statuses", {})
        return str(
            statuses.get((provider, repository, commit_sha), "pending")
        )
