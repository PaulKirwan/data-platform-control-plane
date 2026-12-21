"""Git project manifest sync, signed webhooks and canvas pull requests.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-GITSYNC
# @arch-rel: REL-GIT-API-01
# @arch-rel: REL-API-GIT-01
# @arch-rel: REL-API-API-05
# @arch-rel: REL-API-DB-04

Sync resolves a ref to a pinned commit SHA, fetches and validates the
declarative project manifest and imports project/workspace/asset/principal
state transactionally with commit provenance. Webhooks are HMAC-SHA256 signed,
commit-pinned and idempotently tracked for replay rejection; they only enqueue
a sync. Canvas edits export a validated manifest as a reviewable pull request.
No credentials are accepted in API payloads or manifests.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any, Callable, Mapping, Protocol

import yaml

from ...observability.audit import AuditRecorder
from ...governance.contracts.validator import ContractValidationError, ContractValidator
from ...core.errors import DomainError, NotFoundError, ServiceUnavailableError, ValidationError
from .provider import (
    GitProviderClient,
    validate_commit_sha,
    validate_manifest_path,
)
from ...identity.oidc import Principal
from ...identity.rbac import Authorizer
from ...persistence.repository import new_id, utc_now

PROVIDERS = ("github", "gitlab", "generic", "forgejo", "gitea")
ACTIONS = ("sync", "plan", "apply")
MAX_MANIFEST_BYTES = 1_000_000
SYNC_REQUEST_KEYS = {
    "provider",
    "repository",
    "ref",
    "manifestPath",
    "action",
    "rationale",
}
PULL_REQUEST_ACTIONS = {"opened", "synchronize", "reopened"}


def validate_sync_request(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ValidationError("sync request must be a JSON object")
    errors: list[dict[str, str]] = []
    unknown = set(payload) - SYNC_REQUEST_KEYS
    for key in sorted(unknown):
        errors.append(
            {
                "path": str(key),
                "message": "unknown field is not allowed in sync request",
            }
        )
    for required in ("provider", "repository", "ref", "manifestPath", "action"):
        if required not in payload:
            errors.append(
                {"path": required, "message": f"{required} is required"}
            )
    if errors:
        raise ValidationError("invalid sync request", details=errors)
    provider = payload.get("provider")
    if provider not in PROVIDERS:
        errors.append(
            {
                "path": "provider",
                "message": f"provider must be one of {', '.join(PROVIDERS)}",
            }
        )
    action = payload.get("action")
    if action not in ACTIONS:
        errors.append(
            {
                "path": "action",
                "message": f"action must be one of {', '.join(ACTIONS)}",
            }
        )
    repository = payload.get("repository")
    if (
        not isinstance(repository, str)
        or not repository
        or len(repository) > 200
        or any(char.isspace() for char in repository)
        or ".." in repository
    ):
        errors.append(
            {"path": "repository", "message": "invalid repository identifier"}
        )
    ref = payload.get("ref")
    if (
        not isinstance(ref, str)
        or not ref
        or len(ref) > 256
        or any(char.isspace() for char in ref)
        or ".." in ref
    ):
        errors.append({"path": "ref", "message": "invalid git ref"})
    rationale = payload.get("rationale")
    if rationale is not None and (
        not isinstance(rationale, str) or len(rationale) > 1000
    ):
        errors.append(
            {"path": "rationale", "message": "rationale must be a short string"}
        )
    try:
        manifest_path = validate_manifest_path(payload.get("manifestPath"))
    except ValidationError as exc:
        errors.extend(exc.details or [])
        manifest_path = ""
    if errors:
        raise ValidationError("invalid sync request", details=errors)
    return {
        "provider": provider,
        "repository": repository,
        "ref": ref,
        "manifestPath": manifest_path,
        "action": action,
        "rationale": rationale,
    }


def verify_webhook_signature(
    secret: str, body: bytes, signature_header: str | None
) -> None:
    if not secret:
        raise ServiceUnavailableError(
            "git webhook secret is not configured",
            code="webhook_unconfigured",
        )
    if not signature_header or not signature_header.startswith("sha256="):
        raise DomainError(
            401,
            "invalid_webhook_signature",
            "missing or malformed webhook signature",
        )
    provided = signature_header.split("=", 1)[1].strip()
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided, expected):
        raise DomainError(
            401,
            "invalid_webhook_signature",
            "webhook signature verification failed",
        )


def _sanitize_error(exc: Exception) -> str:
    if isinstance(exc, ContractValidationError):
        first = (exc.details or [{"path": "", "message": ""}])[0]
        path = first.get("path") or "$"
        return f"manifest contract validation failed at {path}"
    if isinstance(exc, DomainError):
        return exc.detail[:500]
    if isinstance(exc, (json.JSONDecodeError, yaml.YAMLError)):
        return f"manifest parse failed ({exc.__class__.__name__})"
    return f"sync failed ({exc.__class__.__name__})"


class GitSyncRepository(Protocol):
    def get_git_connection(
        self, provider: str, repository: str
    ) -> dict[str, Any] | None: ...
    def create_git_sync(self, data: Mapping[str, Any]) -> dict[str, Any]: ...
    def get_git_sync(self, sync_id: str) -> dict[str, Any] | None: ...
    def update_git_sync(self, sync_id: str, **fields: Any) -> dict[str, Any]: ...
    def record_webhook_delivery(
        self,
        provider: str,
        delivery_id: str,
        *,
        event_type: str,
        payload_sha256: str,
        status: str,
        sync_id: str | None = None,
    ) -> bool: ...
    def get_webhook_delivery(
        self, provider: str, delivery_id: str
    ) -> dict[str, Any] | None: ...
    def apply_manifest(
        self, manifest: Mapping[str, Any], provenance: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def create_deployment(
        self, workspace_id: str, data: Mapping[str, Any]
    ) -> dict[str, Any]: ...
    def get_project(self, project_id: str) -> dict[str, Any] | None: ...
    def list_workspaces(self, project_id: str) -> list[dict[str, Any]]: ...
    def list_assets(self, workspace_id: str) -> list[dict[str, Any]]: ...


class GitSyncService:
    def __init__(
        self,
        repository: GitSyncRepository,
        provider_client: GitProviderClient,
        validator: ContractValidator,
        audit: AuditRecorder,
        *,
        authorizer: Authorizer,
        webhook_secret: str = "",
        webhook_secret_previous: str = "",
        service: str = "control-plane-api",
        environment: str = "development",
        clock: Callable[[], str] | None = None,
        id_factory: Callable[[str], str] | None = None,
    ) -> None:
        self.repository = repository
        self.provider_client = provider_client
        self.validator = validator
        self.audit = audit
        self.authorizer = authorizer
        self.webhook_secret = webhook_secret
        self.webhook_secret_previous = webhook_secret_previous
        self.service = service
        self.environment = environment
        self._clock = clock or utc_now
        self._id = id_factory or new_id

    def _profiles(self, principal: Principal):
        return self.authorizer.profiles_for(principal)

    # ------------------------------------------------------------------
    # Project manifest sync
    # ------------------------------------------------------------------
    def sync_project(
        self,
        principal: Principal,
        payload: Mapping[str, Any],
        *,
        correlation_id: str | None = None,
        via: str = "api",
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        try:
            request = validate_sync_request(payload)
        except ValidationError as exc:
            self.audit.record(
                principal,
                action="git.project.sync_rejected",
                resource_type="git_sync",
                resource_id="-",
                outcome="failed",
                profiles=profiles,
                rationale=payload.get("rationale") if isinstance(payload, Mapping) and isinstance(payload.get("rationale"), str) else None,
                correlation_id=correlation_id,
                metadata={
                    "error": _sanitize_error(exc),
                    "via": via,
                    "details": exc.details,
                },
            )
            raise
        sync = self.repository.create_git_sync(
            {
                "provider": request["provider"],
                "repository": request["repository"],
                "ref": request["ref"],
                "commitSha": "",
                "manifestPath": request["manifestPath"],
                "action": request["action"],
                "status": "syncing",
                "requestedBy": principal.subject,
                "rationale": request.get("rationale"),
            }
        )
        try:
            connection = self.repository.get_git_connection(
                request["provider"], request["repository"]
            )
            credentials_ref = (
                connection.get("credentialsRef") if connection else None
            )
            credentials_ref = str(credentials_ref) if credentials_ref else None
            commit_sha = validate_commit_sha(
                self.provider_client.resolve_ref(
                    request["provider"],
                    request["repository"],
                    request["ref"],
                    credentials_ref=credentials_ref,
                ),
                field="ref",
            )
            self.repository.update_git_sync(
                sync["id"], commitSha=commit_sha, status="syncing"
            )
            manifest_text = self.provider_client.fetch_manifest(
                request["provider"],
                request["repository"],
                commit_sha,
                request["manifestPath"],
                credentials_ref=credentials_ref,
            )
            if not isinstance(manifest_text, str):
                raise ValidationError("manifest content must be text")
            if len(manifest_text.encode("utf-8")) > MAX_MANIFEST_BYTES:
                raise ValidationError("manifest exceeds maximum allowed size")
            try:
                if request["manifestPath"].lower().endswith(".json"):
                    manifest = json.loads(manifest_text)
                else:
                    manifest = yaml.safe_load(manifest_text)
            except (ValueError, yaml.YAMLError) as exc:
                raise ValidationError(
                    "manifest is not valid YAML or JSON"
                ) from exc
            self.validator.validate_project_manifest(manifest)
            self.validator.validate_manifest_profiles(
                manifest, self.authorizer.registry.profiles
            )
            imported = self.repository.apply_manifest(
                manifest,
                {
                    "provider": request["provider"],
                    "repository": request["repository"],
                    "manifestPath": request["manifestPath"],
                    "commitSha": commit_sha,
                },
            )
            deployment_id: str | None = None
            status = "synced"
            if request["action"] in ("plan", "apply") and imported["workspaceIds"]:
                deployment = self.repository.create_deployment(
                    imported["workspaceIds"][0],
                    {
                        "action": request["action"],
                        "status": "queued",
                        "initiator": principal.subject,
                        "executedAs": principal.subject,
                        "rationale": request.get("rationale"),
                        "sourceCommit": commit_sha,
                        "sourceRepository": request["repository"],
                        "sourceManifestPath": request["manifestPath"],
                    },
                )
                deployment_id = deployment["id"]
                if request["action"] == "plan":
                    status = "planned"
            final = self.repository.update_git_sync(
                sync["id"],
                status=status,
                projectId=imported["projectId"],
                commitSha=commit_sha,
                deploymentId=deployment_id,
            )
            self.audit.record(
                principal,
                action="git.project.synced",
                resource_type="project",
                resource_id=imported["projectId"],
                outcome="success",
                profiles=profiles,
                rationale=request.get("rationale"),
                correlation_id=correlation_id,
                metadata={
                    "syncId": sync["id"],
                    "provider": request["provider"],
                    "repository": request["repository"],
                    "ref": request["ref"],
                    "commitSha": commit_sha,
                    "manifestPath": request["manifestPath"],
                    "action": request["action"],
                    "deploymentId": deployment_id,
                    "workspaceCount": len(imported["workspaceIds"]),
                    "assetCount": len(imported["assetIds"]),
                    "via": via,
                },
            )
            return final
        except Exception as exc:
            error = _sanitize_error(exc)
            try:
                self.repository.update_git_sync(
                    sync["id"], status="failed", error=error
                )
            except Exception:  # noqa: BLE001 - preserve original failure
                pass
            self.audit.record(
                principal,
                action="git.project.sync_failed",
                resource_type="git_sync",
                resource_id=sync["id"],
                outcome="failed",
                profiles=profiles,
                rationale=request.get("rationale"),
                correlation_id=correlation_id,
                metadata={
                    "syncId": sync["id"],
                    "provider": request["provider"],
                    "repository": request["repository"],
                    "ref": request["ref"],
                    "manifestPath": request["manifestPath"],
                    "action": request["action"],
                    "error": error,
                    "via": via,
                },
            )
            raise

    # ------------------------------------------------------------------
    # Signed webhooks
    # ------------------------------------------------------------------
    @staticmethod
    def _webhook_event(
        provider: str, event: str, payload: Mapping[str, Any]
    ) -> dict[str, str]:
        repository = (payload.get("repository") or {}).get("full_name")
        if not isinstance(repository, str) or not repository:
            raise DomainError(
                400, "invalid_webhook", "webhook payload has no repository"
            )
        if event == "push":
            if payload.get("deleted") is True:
                raise ValidationError("repository deletion events are not supported")
            ref = payload.get("ref")
            commit = payload.get("after")
        elif event == "pull_request":
            action = payload.get("action")
            if action not in PULL_REQUEST_ACTIONS:
                raise DomainError(
                    400,
                    "invalid_webhook",
                    "pull request action is not supported",
                )
            head = (payload.get("pull_request") or {}).get("head") or {}
            ref = head.get("ref")
            commit = head.get("sha")
        else:
            raise DomainError(
                400, "invalid_webhook", "unsupported webhook event"
            )
        if not isinstance(ref, str) or not ref:
            raise DomainError(400, "invalid_webhook", "webhook payload has no ref")
        commit_sha = validate_commit_sha(commit, field="commitSha")
        return {
            "repository": repository,
            "ref": ref,
            "commitSha": commit_sha,
        }

    def process_webhook(
        self,
        provider: str,
        body: bytes,
        headers: Mapping[str, str],
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        if provider not in PROVIDERS:
            raise ValidationError("unsupported git provider")
        if not self.webhook_secret:
            raise ServiceUnavailableError(
                "git webhook secret is not configured",
                code="webhook_unconfigured",
            )
        normalized_headers = {key.lower(): value for key, value in headers.items()}
        signature_header = normalized_headers.get("x-hub-signature-256")
        candidates = [self.webhook_secret]
        if (
            self.webhook_secret_previous
            and self.webhook_secret_previous != self.webhook_secret
        ):
            candidates.append(self.webhook_secret_previous)
        last_error: DomainError | None = None
        for candidate in candidates:
            try:
                verify_webhook_signature(candidate, body, signature_header)
                last_error = None
                break
            except DomainError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        delivery_id = (normalized_headers.get("x-github-delivery") or "").strip()
        if not delivery_id:
            raise DomainError(
                400, "invalid_webhook", "missing webhook delivery id"
            )
        event = (normalized_headers.get("x-github-event") or "").strip()
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise DomainError(
                400, "invalid_webhook", "webhook payload is not valid JSON"
            ) from exc
        if not isinstance(payload, dict):
            raise DomainError(
                400, "invalid_webhook", "webhook payload must be an object"
            )
        parsed = self._webhook_event(provider, event, payload)
        connection = self.repository.get_git_connection(
            provider, parsed["repository"]
        )
        if connection is None:
            raise DomainError(
                422,
                "webhook_repository_unconfigured",
                "repository is not configured for control-plane sync",
            )
        existing = self.repository.get_webhook_delivery(provider, delivery_id)
        if existing is not None:
            raise DomainError(
                403,
                "webhook_replay",
                "webhook delivery has already been processed",
            )
        payload_sha256 = hashlib.sha256(body).hexdigest()
        sync_id = new_id("sync")
        sync = self.repository.create_git_sync(
            {
                "id": sync_id,
                "provider": provider,
                "repository": parsed["repository"],
                "ref": parsed["ref"],
                "commitSha": parsed["commitSha"],
                "manifestPath": connection["manifestPath"],
                "action": "sync",
                "status": "queued",
                "requestedBy": f"git-webhook:{provider}",
                "rationale": f"{event} delivery {delivery_id}",
            }
        )
        recorded = self.repository.record_webhook_delivery(
            provider,
            delivery_id,
            event_type=event,
            payload_sha256=payload_sha256,
            status="accepted",
            sync_id=sync["id"],
        )
        if not recorded:
            raise DomainError(
                403,
                "webhook_replay",
                "webhook delivery has already been processed",
            )
        actor = Principal(
            subject=f"git-{provider}",
            kind="service_principal",
            display_name="Git webhook",
            groups=frozenset(),
            audiences=frozenset(),
        )
        self.audit.record(
            actor,
            action="git.webhook.accepted",
            resource_type="git_sync",
            resource_id=sync["id"],
            outcome="success",
            profiles=(),
            rationale=f"{event} delivery {delivery_id}",
            correlation_id=correlation_id,
            metadata={
                "provider": provider,
                "repository": parsed["repository"],
                "ref": parsed["ref"],
                "commitSha": parsed["commitSha"],
                "manifestPath": connection["manifestPath"],
                "deliveryId": delivery_id,
                "eventType": event,
                "payloadSha256": payload_sha256,
            },
        )
        return {
            "status": "queued",
            "sync": sync,
            "deliveryId": delivery_id,
        }

    # ------------------------------------------------------------------
    # Canvas pull-request export
    # ------------------------------------------------------------------
    def _export_manifest(self, project: Mapping[str, Any]) -> dict[str, Any]:
        workspaces_out: list[dict[str, Any]] = []
        for workspace in self.repository.list_workspaces(project["id"]):
            assets_out: list[dict[str, Any]] = []
            for record in self.repository.list_assets(workspace["id"]):
                asset: dict[str, Any] = {}
                for key in (
                    "id",
                    "name",
                    "description",
                    "kind",
                    "owner",
                    "classification",
                    "freshnessSla",
                    "schemaVersion",
                    "contract",
                    "projectProfile",
                    "servicePrincipal",
                    "configuration",
                    "trust",
                ):
                    if record.get(key) is not None:
                        asset[key] = record[key]
                asset["workspaceId"] = workspace["name"]
                asset["links"] = list(record.get("links") or [])
                assets_out.append(asset)
            workspace_out: dict[str, Any] = {
                "name": workspace["name"],
                "environment": workspace["environment"],
                "assets": assets_out,
            }
            if workspace.get("deploymentTargetId"):
                workspace_out["deploymentTarget"] = workspace["deploymentTargetId"]
            workspaces_out.append(workspace_out)
        metadata: dict[str, Any] = {
            "name": project["name"],
            "owner": project["owner"],
        }
        if project.get("description"):
            metadata["description"] = project["description"]
        return {
            "apiVersion": "control-plane.data-platform/v1alpha1",
            "kind": "Project",
            "metadata": metadata,
            "spec": {
                "projectProfile": project["projectProfile"],
                "workspaces": workspaces_out,
            },
        }

    def open_canvas_pull_request(
        self,
        principal: Principal,
        project_id: str,
        *,
        branch: str,
        title: str,
        body: str,
        base: str | None = None,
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
        if not provider or not repository or not manifest_path:
            raise ValidationError(
                "project has no Git source configured for pull requests"
            )
        base_branch = base or source.get("defaultBranch") or "main"
        credentials_ref = source.get("credentialsRef")
        credentials_ref = str(credentials_ref) if credentials_ref else None
        manifest = self._export_manifest(project)
        self.validator.validate_project_manifest(manifest)
        content = yaml.safe_dump(manifest, sort_keys=False)
        try:
            result = self.provider_client.open_pull_request(
                provider,
                repository,
                branch=branch,
                base=base_branch,
                manifest_path=manifest_path,
                content=content,
                title=title,
                body=body,
                credentials_ref=credentials_ref,
            )
        except Exception as exc:
            self.audit.record(
                principal,
                action="git.project.canvas_pr_failed",
                resource_type="project",
                resource_id=project_id,
                outcome="failed",
                profiles=profiles,
                correlation_id=correlation_id,
                metadata={
                    "provider": provider,
                    "repository": repository,
                    "branch": branch,
                    "base": base_branch,
                    "manifestPath": manifest_path,
                    "error": _sanitize_error(exc),
                },
            )
            raise
        self.audit.record(
            principal,
            action="git.project.canvas_pr_opened",
            resource_type="project",
            resource_id=project_id,
            outcome="success",
            profiles=profiles,
            correlation_id=correlation_id,
            metadata={
                "provider": provider,
                "repository": repository,
                "branch": branch,
                "base": base_branch,
                "manifestPath": manifest_path,
                "title": title,
                "pullRequestNumber": result.get("number"),
                "pullRequestUrl": result.get("url"),
            },
        )
        return result
