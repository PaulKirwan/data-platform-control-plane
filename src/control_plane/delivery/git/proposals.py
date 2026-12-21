"""Project repository binding, Git proposal creation and status/drift refresh.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-GITPROPOSALS
# @arch-rel: REL-API-FORGE-01
# @arch-rel: REL-API-DATAPLATFORM-03
"""
from __future__ import annotations

import base64
import copy
import json
import re
from typing import Any, Callable, Mapping

import yaml

from ...governance.contracts.validator import ContractValidator
from ...core.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from ..git.export import (
    canonical_hash,
    dump_manifest_yaml,
    export_project_manifest,
)
from ..git.provider import validate_commit_sha, validate_manifest_path
from ...secrets.broker import validate_secret_reference
from ...identity.oidc import Principal
from ...identity.rbac import Authorizer
from ...observability.audit import AuditRecorder
from ...persistence.repository import new_id, utc_now

SUPPORTED_PROPOSAL_PROVIDERS = ("github", "gitlab", "generic", "forgejo", "gitea")
DELIVERY_MODES = ("git-managed", "ui-managed")
BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


def validate_branch_name(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not BRANCH_RE.fullmatch(value)
        or ".." in value
        or value.endswith("/")
        or value.endswith(".lock")
    ):
        raise ValidationError("branch name is invalid")
    return value


def _sanitize_error(exc: Exception) -> str:
    return f"{exc.__class__.__name__}: {getattr(exc, 'code', '')}".strip(": ")


class GitProposalService:
    def __init__(
        self,
        repository: Any,
        provider_client: Any,
        validator: ContractValidator,
        audit: AuditRecorder,
        *,
        authorizer: Authorizer,
        service: str = "control-plane-api",
        environment: str = "development",
        clock: Callable[[], str] = utc_now,
    ) -> None:
        self.repository = repository
        self.provider_client = provider_client
        self.validator = validator
        self.audit = audit
        self.authorizer = authorizer
        self.service = service
        self.environment = environment
        self.clock = clock

    def _profiles(self, principal: Principal):
        return self.authorizer.profiles_for(principal)

    def bind_repository(
        self,
        principal: Principal,
        project_id: str,
        payload: Mapping[str, Any],
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        provider = payload.get("provider")
        if provider not in SUPPORTED_PROPOSAL_PROVIDERS:
            raise ValidationError("unsupported git provider")
        repository = payload.get("repository")
        if (
            not isinstance(repository, str)
            or not repository
            or len(repository) > 200
            or any(char.isspace() for char in repository)
            or ".." in repository
        ):
            raise ValidationError("repository identifier is invalid")
        manifest_path = validate_manifest_path(payload.get("manifestPath"))
        credentials_ref = payload.get("credentialsRef")
        if credentials_ref is not None:
            if not isinstance(credentials_ref, str) or any(
                char.isspace() for char in credentials_ref
            ):
                raise ValidationError(
                    "credentialsRef must be a secret:// reference"
                )
            credentials_ref = validate_secret_reference(credentials_ref)
        default_branch = payload.get("defaultBranch") or "main"
        if not isinstance(default_branch, str) or not default_branch.strip():
            raise ValidationError("defaultBranch is invalid")
        delivery_mode = payload.get("deliveryMode") or "git-managed"
        if delivery_mode not in DELIVERY_MODES:
            raise ValidationError("deliveryMode must be git-managed or ui-managed")
        if self.repository.get_project(project_id) is None:
            raise NotFoundError(f"project {project_id!r} not found")
        updated = self.repository.update_project_repository(
            project_id,
            {
                "provider": provider,
                "repository": repository,
                "manifestPath": manifest_path,
                "credentialsRef": credentials_ref,
                "defaultBranch": default_branch,
                "deliveryMode": delivery_mode,
            },
        )
        self.audit.record(
            principal,
            action="git.repository.bound",
            resource_type="project",
            resource_id=project_id,
            outcome="success",
            profiles=profiles,
            rationale="bind project repository",
            correlation_id=correlation_id,
            metadata={
                "provider": provider,
                "repository": repository,
                "manifestPath": manifest_path,
                "defaultBranch": default_branch,
                "deliveryMode": delivery_mode,
                "credentialsReference": bool(credentials_ref),
            },
        )
        return updated

    def _drift(self, project: Mapping[str, Any], local_manifest: Mapping[str, Any]) -> dict[str, Any]:
        source = project.get("source") or {}
        provider = str(source.get("provider") or "")
        repository = str(source.get("repository") or "")
        manifest_path = str(source.get("manifestPath") or "")
        credentials_ref = source.get("credentialsRef")
        credentials_ref = str(credentials_ref) if credentials_ref else None
        local_hash = canonical_hash(local_manifest)
        drift: dict[str, Any] = {
            "status": "unknown",
            "localHash": local_hash,
            "remoteHash": None,
            "repositoryCommit": None,
        }
        if not provider or not repository or not manifest_path:
            return drift
        try:
            base_branch = str(source.get("defaultBranch") or "main")
            remote_commit = self.provider_client.resolve_ref(
                provider,
                repository,
                base_branch,
                credentials_ref=credentials_ref,
            )
            remote_text = self.provider_client.fetch_manifest(
                provider,
                repository,
                remote_commit,
                manifest_path,
                credentials_ref=credentials_ref,
            )
            if manifest_path.lower().endswith(".json"):
                remote_manifest = json.loads(remote_text)
            else:
                remote_manifest = yaml.safe_load(remote_text)
            if not isinstance(remote_manifest, Mapping):
                return drift
            remote_hash = canonical_hash(remote_manifest)
            drift.update(
                {
                    "status": "in-sync" if remote_hash == local_hash else "drifted",
                    "remoteHash": remote_hash,
                    "repositoryCommit": remote_commit,
                }
            )
        except Exception:  # noqa: BLE001 - drift unknown fails safe
            return drift
        return drift

    def create_proposal(
        self,
        principal: Principal,
        project_id: str,
        payload: Mapping[str, Any],
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        project = self.repository.get_project(project_id)
        if project is None:
            raise NotFoundError(f"project {project_id!r} not found")
        source = project.get("source") or {}
        provider = source.get("provider")
        repository = source.get("repository")
        manifest_path = source.get("manifestPath")
        credentials_ref = source.get("credentialsRef")
        credentials_ref = str(credentials_ref) if credentials_ref else None
        if not provider or not repository or not manifest_path:
            raise ValidationError(
                "project has no Git source configured; bind a repository first"
            )
        if provider not in SUPPORTED_PROPOSAL_PROVIDERS:
            raise ValidationError("unsupported git provider")
        title = payload.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 300:
            raise ValidationError("proposal title is required")
        body = payload.get("body", "")
        if not isinstance(body, str) or len(body) > 5000:
            raise ValidationError("proposal body is invalid")
        base = payload.get("base") or source.get("defaultBranch") or "main"
        if not isinstance(base, str) or not base or len(base) > 200:
            raise ValidationError("base branch is invalid")
        requested_base = payload.get("baseCommitSha")
        if requested_base is not None:
            requested_base = validate_commit_sha(
                requested_base, field="baseCommitSha"
            )
        branch = payload.get("branch") or f"control-plane/proposal-{new_id('pr')}"
        validate_branch_name(branch)
        if branch == base:
            raise ValidationError("proposal branch must differ from base branch")
        manifest = export_project_manifest(self.repository, project)
        self.validator.validate_project_manifest(manifest)
        content = dump_manifest_yaml(manifest)
        try:
            resolved_base = validate_commit_sha(
                self.provider_client.resolve_ref(
                    provider,
                    repository,
                    base,
                    credentials_ref=credentials_ref,
                ),
                field="base",
            )
            if requested_base is not None and requested_base != resolved_base:
                raise DomainError(
                    409,
                    "base_commit_changed",
                    "base branch moved; refresh and re-apply the proposal",
                    details={
                        "expectedBaseCommitSha": requested_base,
                        "currentBaseCommitSha": resolved_base,
                    },
                )
            result = self.provider_client.create_proposal(
                provider,
                repository,
                branch=branch,
                base=base,
                base_commit_sha=resolved_base,
                manifest_path=manifest_path,
                content=content,
                title=title.strip(),
                body=body,
                credentials_ref=credentials_ref,
            )
            commit_sha = validate_commit_sha(
                result.get("commitSha"), field="commitSha"
            )
            pipeline_status = "pending"
            try:
                pipeline_status = str(
                    self.provider_client.get_commit_status(
                        provider,
                        repository,
                        commit_sha,
                        credentials_ref=credentials_ref,
                    )
                )
            except Exception:  # noqa: BLE001 - status unknown fails safe
                pipeline_status = "unknown"
            drift = self._drift(project, manifest)
            record = self.repository.create_project_proposal(
                {
                    "projectId": project_id,
                    "provider": provider,
                    "repository": repository,
                    "branch": branch,
                    "baseBranch": base,
                    "baseCommitSha": resolved_base,
                    "commitSha": commit_sha,
                    "manifestPath": manifest_path,
                    "title": title.strip(),
                    "body": body,
                    "pullRequestNumber": result.get("number"),
                    "pullRequestUrl": result.get("url"),
                    "pipelineStatus": pipeline_status,
                    "drift": drift,
                    "createdBy": principal.subject,
                }
            )
            self.audit.record(
                principal,
                action="git.proposal.created",
                resource_type="git_proposal",
                resource_id=record["id"],
                outcome="success",
                profiles=profiles,
                rationale=title.strip(),
                correlation_id=correlation_id,
                metadata={
                    "projectId": project_id,
                    "provider": provider,
                    "repository": repository,
                    "branch": branch,
                    "baseCommitSha": resolved_base,
                    "commitSha": commit_sha,
                    "manifestPath": manifest_path,
                    "pullRequestNumber": result.get("number"),
                    "pullRequestUrl": result.get("url"),
                    "pipelineStatus": pipeline_status,
                },
            )
            return record
        except Exception as exc:
            self.audit.record(
                principal,
                action="git.proposal.failed",
                resource_type="project",
                resource_id=project_id,
                outcome="failed",
                profiles=profiles,
                rationale=title.strip() if isinstance(title, str) else None,
                correlation_id=correlation_id,
                metadata={
                    "projectId": project_id,
                    "provider": provider,
                    "repository": repository,
                    "branch": branch,
                    "error": _sanitize_error(exc),
                },
            )
            raise

    def get_proposal(
        self,
        principal: Principal,
        project_id: str,
        proposal_id: str,
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        proposal = self.repository.get_project_proposal(proposal_id, project_id)
        if proposal is None:
            raise NotFoundError(f"proposal {proposal_id!r} not found")
        project = self.repository.get_project(project_id)
        if project is None:
            raise NotFoundError(f"project {project_id!r} not found")
        pipeline_status = proposal.get("pipelineStatus") or "unknown"
        source = project.get("source") or {}
        credentials_ref = source.get("credentialsRef")
        credentials_ref = str(credentials_ref) if credentials_ref else None
        try:
            pipeline_status = str(
                self.provider_client.get_commit_status(
                    proposal["provider"],
                    proposal["repository"],
                    proposal["commitSha"],
                    credentials_ref=credentials_ref,
                )
            )
        except Exception:  # noqa: BLE001
            pipeline_status = "unknown"
        manifest = export_project_manifest(self.repository, project)
        drift = self._drift(project, manifest)
        updated = self.repository.update_project_proposal(
            proposal_id, pipelineStatus=pipeline_status, drift=drift
        )
        self.audit.record(
            principal,
            action="git.proposal.status_refreshed",
            resource_type="git_proposal",
            resource_id=proposal_id,
            outcome="success",
            profiles=profiles,
            rationale="refresh proposal pipeline and drift status",
            correlation_id=correlation_id,
            metadata={
                "projectId": project_id,
                "pipelineStatus": pipeline_status,
                "driftStatus": drift.get("status"),
            },
        )
        return updated

    def list_proposals(self, project_id: str) -> list[dict[str, Any]]:
        return self.repository.list_project_proposals(project_id)
