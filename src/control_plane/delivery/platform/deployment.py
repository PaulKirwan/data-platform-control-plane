"""Platform Deployment API client and UI-managed promotion service.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-PROMOTION
# @arch-rel: REL-API-DATAPLATFORM-03

The control plane never executes project deployment for these flows: it stores
immutable versions, computes diffs, enforces separation-of-duties approval and
calls the environment-aware platform Deployment API with a scoped
service-principal token. Secrets and tokens are never logged or returned.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Mapping

import httpx

from ...core.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from ..git.export import canonical_hash, export_project_manifest
from ...identity.oidc import Principal
from ...identity.rbac import Authorizer
from ...observability.audit import AuditRecorder
from ...persistence.repository import utc_now

ENVIRONMENTS = ("develop", "uat", "production")
PROMOTION_ACTIONS = ("apply", "rollback")


class HttpPlatformDeploymentClient:
    def __init__(
        self,
        *,
        base_url: str,
        token_url: str,
        client_id: str,
        client_secret: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.transport = transport
        self.timeout = timeout
        self._token: str = ""
        self._expires_at: float = 0.0

    def _access_token(self) -> str:
        if self._token and time.monotonic() < self._expires_at - 10:
            return self._token
        if not self.client_secret:
            raise ServiceUnavailableError(
                "platform deployment client credentials are not configured",
                code="platform_deployment_unavailable",
            )
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.post(
                    self.token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                        "scope": "openid",
                    },
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "platform deployment identity exchange unavailable",
                code="platform_deployment_unavailable",
            ) from exc
        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "platform deployment identity exchange failed",
                code="platform_deployment_unavailable",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "platform deployment identity exchange returned invalid JSON",
                code="platform_deployment_unavailable",
            ) from exc
        token = payload.get("access_token") if isinstance(payload, Mapping) else None
        if not isinstance(token, str) or not token:
            raise ServiceUnavailableError(
                "platform deployment identity exchange returned no token",
                code="platform_deployment_unavailable",
            )
        expires_in = payload.get("expires_in", 300) if isinstance(payload, Mapping) else 300
        self._token = token
        self._expires_at = time.monotonic() + max(
            30.0, float(expires_in) if isinstance(expires_in, (int, float)) else 300.0
        )
        return token

    def _request(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        token = self._access_token()
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.request(
                    method,
                    f"{self.base_url}{path}",
                    json=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "platform deployment API unavailable",
                code="platform_deployment_unavailable",
            ) from exc
        if response.status_code in (401, 403, 404, 409, 422) or response.status_code >= 500:
            raise ServiceUnavailableError(
                "platform deployment API rejected the request",
                code="platform_deployment_unavailable",
            )
        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "platform deployment API returned an error",
                code="platform_deployment_unavailable",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "platform deployment API returned invalid JSON",
                code="platform_deployment_unavailable",
            ) from exc
        if not isinstance(payload, Mapping):
            raise ServiceUnavailableError(
                "platform deployment API returned an invalid response",
                code="platform_deployment_unavailable",
            )
        return dict(payload)

    def store_version(
        self,
        project_id: str,
        version: str,
        desired_state: Mapping[str, Any],
        *,
        actor: str,
    ) -> dict[str, Any]:
        return self._request(
            "PUT",
            f"/api/v1/projects/{project_id}/versions/{version}",
            {
                "desiredState": dict(desired_state),
                "metadata": {"source": "control-plane", "requestedBy": actor},
            },
        )

    def plan(self, environment: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/environments/{environment}/deployments",
            dict(payload),
        )

    def apply(self, environment: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/environments/{environment}/deployments",
            dict(payload),
        )

    def rollback(self, environment: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/environments/{environment}/deployments",
            dict(payload),
        )


def _diff(old: Any, new: Any, path: str = "") -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    if isinstance(old, Mapping) and isinstance(new, Mapping):
        for key in sorted(set(old) | set(new)):
            child_path = f"{path}.{key}" if path else str(key)
            if key not in old:
                changes.append({"path": child_path, "change": "added", "after": new[key]})
            elif key not in new:
                changes.append({"path": child_path, "change": "removed", "before": old[key]})
            else:
                changes.extend(_diff(old[key], new[key], child_path))
        return changes
    if isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            changes.append(
                {
                    "path": path,
                    "change": "changed",
                    "beforeCount": len(old),
                    "afterCount": len(new),
                }
            )
            return changes
        for index, (before, after) in enumerate(zip(old, new)):
            changes.extend(_diff(before, after, f"{path}[{index}]"))
        return changes
    if old != new:
        changes.append({"path": path, "change": "changed", "before": old, "after": new})
    return changes


class PromotionService:
    def __init__(
        self,
        repository: Any,
        platform_client: Any | None,
        audit: AuditRecorder,
        *,
        authorizer: Authorizer,
        clock: Callable[[], str] = utc_now,
    ) -> None:
        self.repository = repository
        self.platform_client = platform_client
        self.audit = audit
        self.authorizer = authorizer
        self.clock = clock

    def _profiles(self, principal: Principal):
        return self.authorizer.profiles_for(principal)

    def create_version(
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
        if project.get("deliveryMode") != "ui-managed":
            raise DomainError(
                409,
                "git_managed_project",
                "git-managed projects deploy through their Git pipeline, not UI-managed versions",
            )
        manifest = export_project_manifest(self.repository, project)
        sha256 = canonical_hash(manifest)
        record = self.repository.create_project_version(
            project_id,
            desired_state=manifest,
            sha256=sha256,
            source_environment=payload.get("sourceEnvironment"),
            created_by=principal.subject,
        )
        self.audit.record(
            principal,
            action="project.version.created",
            resource_type="project_version",
            resource_id=record["id"],
            outcome="success",
            profiles=profiles,
            rationale=str(payload.get("rationale") or "immutable project version"),
            correlation_id=correlation_id,
            metadata={
                "projectId": project_id,
                "version": record["version"],
                "sha256": sha256,
                "sourceEnvironment": record.get("sourceEnvironment"),
            },
        )
        return record

    def list_versions(self, project_id: str) -> list[dict[str, Any]]:
        return self.repository.list_project_versions(project_id)

    def create_promotion(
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
        if project.get("deliveryMode") != "ui-managed":
            raise DomainError(
                409,
                "git_managed_project",
                "git-managed projects deploy through their Git pipeline, not UI-managed promotion",
            )
        environment = payload.get("environment")
        if environment not in ENVIRONMENTS:
            raise ValidationError("environment must be develop, uat or production")
        action = payload.get("action")
        if action not in PROMOTION_ACTIONS:
            raise ValidationError("action must be apply or rollback")
        rationale = payload.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
            raise ValidationError("rationale is required")
        version_name = payload.get("version")
        version_record: dict[str, Any] | None = None
        if action == "apply":
            if not isinstance(version_name, str) or not version_name.strip():
                raise ValidationError("version is required for apply promotions")
            version_record = self.repository.get_project_version(
                project_id, version_name
            )
            if version_record is None:
                raise NotFoundError(
                    f"project version {version_name!r} not found"
                )
        elif version_name is not None:
            if not isinstance(version_name, str) or not version_name.strip():
                raise ValidationError("version is invalid")
            version_record = self.repository.get_project_version(
                project_id, version_name
            )
            if version_record is None:
                raise NotFoundError(f"project version {version_name!r} not found")
        prior = [
            item
            for item in self.repository.list_project_promotions(project_id)
            if item.get("environment") == environment
            and item.get("action") == "apply"
            and item.get("status") == "applied"
        ]
        prior_version = None
        if prior and prior[0].get("version"):
            prior_version = self.repository.get_project_version(
                project_id, str(prior[0]["version"])
            )
        if action == "apply" and version_record is not None:
            changes = _diff(
                prior_version.get("desiredState") if prior_version else {},
                version_record.get("desiredState") or {},
            )
            diff = {
                "environment": environment,
                "fromVersion": prior_version.get("version") if prior_version else None,
                "toVersion": version_record.get("version"),
                "summary": {
                    "total": len(changes),
                    "added": sum(1 for c in changes if c["change"] == "added"),
                    "removed": sum(1 for c in changes if c["change"] == "removed"),
                    "changed": sum(1 for c in changes if c["change"] == "changed"),
                },
                "changes": changes,
            }
        else:
            diff = {
                "environment": environment,
                "action": "rollback",
                "version": version_name,
                "summary": {"total": 0, "added": 0, "removed": 0, "changed": 0},
                "changes": [],
            }
        record = self.repository.create_project_promotion(
            {
                "projectId": project_id,
                "version": version_name,
                "environment": environment,
                "sourceEnvironment": payload.get("sourceEnvironment"),
                "action": action,
                "rationale": rationale.strip(),
                "diff": diff,
                "requestedBy": principal.subject,
            }
        )
        self.audit.record(
            principal,
            action="project.promotion.requested",
            resource_type="project_promotion",
            resource_id=record["id"],
            outcome="success",
            profiles=profiles,
            rationale=rationale.strip(),
            correlation_id=correlation_id,
            metadata={
                "projectId": project_id,
                "environment": environment,
                "version": version_name,
                "promotionAction": action,
                "diffSummary": diff.get("summary", {}),
            },
        )
        return record

    def approve_promotion(
        self,
        principal: Principal,
        project_id: str,
        promotion_id: str,
        rationale: str,
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        promotion = self.repository.get_project_promotion(promotion_id, project_id)
        if promotion is None:
            raise NotFoundError(f"promotion {promotion_id!r} not found")
        project = self.repository.get_project(project_id)
        if project is None:
            raise NotFoundError(f"project {project_id!r} not found")
        if project.get("deliveryMode") != "ui-managed":
            raise DomainError(409, "git_managed_project", "project is not ui-managed")
        if promotion.get("status") != "pending_approval":
            raise ConflictError("promotion request is not pending approval")
        if promotion.get("requestedBy") == principal.subject:
            raise DomainError(
                409,
                "separation_of_duties_violation",
                "approver must differ from the promotion requester",
            )
        if self.platform_client is None:
            raise ServiceUnavailableError(
                "platform deployment API is not configured",
                code="platform_deployment_unavailable",
            )
        environment = promotion["environment"]
        action = promotion["action"]
        version_name = promotion.get("version")
        version_record = None
        if action == "apply":
            if not isinstance(version_name, str):
                raise ValidationError("promotion has no version")
            version_record = self.repository.get_project_version(
                project_id, version_name
            )
            if version_record is None:
                self.repository.update_project_promotion(
                    promotion_id, status="failed", error="version_not_found"
                )
                raise NotFoundError(f"project version {version_name!r} not found")
        workspace_id = f"{project['name']}-{environment}"
        source: dict[str, Any] = {
            "provider": "control-plane",
            "repository": (project.get("source") or {}).get("repository")
            or f"control-plane/{project['name']}",
        }
        if version_name:
            source["version"] = str(version_name)
        try:
            if action == "apply":
                assert version_record is not None
                self.platform_client.store_version(
                    project_id,
                    str(version_name),
                    version_record["desiredState"],
                    actor=principal.subject,
                )
                plan_payload = {
                    "projectId": project_id,
                    "workspaceId": workspace_id,
                    "action": "plan",
                    "versionRef": f"{project_id}@{version_name}",
                    "source": source,
                    "idempotencyKey": f"promotion-{promotion_id}-plan",
                }
                plan_result = self.platform_client.plan(environment, plan_payload)
                plan_hash = str(plan_result.get("planHash") or "")
                if not plan_hash:
                    raise ServiceUnavailableError(
                        "platform deployment API returned no plan hash",
                        code="platform_deployment_unavailable",
                    )
                apply_payload = {
                    **plan_payload,
                    "action": "apply",
                    "planHash": plan_hash,
                    "idempotencyKey": f"promotion-{promotion_id}-apply",
                }
                apply_result = self.platform_client.apply(
                    environment, apply_payload
                )
                updated = self.repository.update_project_promotion(
                    promotion_id,
                    status="applied",
                    approvedBy=principal.subject,
                    platformDeploymentId=apply_result.get("id"),
                    planHash=plan_hash,
                    result={"plan": plan_result, "apply": apply_result},
                )
                audit_status = "applied"
            else:
                rollback_payload = {
                    "projectId": project_id,
                    "workspaceId": workspace_id,
                    "action": "rollback",
                    "source": source,
                    "idempotencyKey": f"promotion-{promotion_id}-rollback",
                }
                rollback_result = self.platform_client.rollback(
                    environment, rollback_payload
                )
                plan_hash = rollback_result.get("planHash")
                updated = self.repository.update_project_promotion(
                    promotion_id,
                    status="rolled_back",
                    approvedBy=principal.subject,
                    platformDeploymentId=rollback_result.get("id"),
                    planHash=plan_hash,
                    result={"rollback": rollback_result},
                )
                audit_status = "rolled_back"
        except DomainError as exc:
            self.repository.update_project_promotion(
                promotion_id,
                status="failed",
                approvedBy=principal.subject,
                error=str(getattr(exc, "code", "platform_deployment_unavailable")),
            )
            self.audit.record(
                principal,
                action="project.promotion.failed",
                resource_type="project_promotion",
                resource_id=promotion_id,
                outcome="failed",
                profiles=profiles,
                rationale=rationale,
                correlation_id=correlation_id,
                metadata={
                    "projectId": project_id,
                    "environment": environment,
                    "version": version_name,
                    "promotionAction": action,
                    "error": str(getattr(exc, "code", "platform_deployment_unavailable")),
                },
            )
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed without secret detail
            self.repository.update_project_promotion(
                promotion_id,
                status="failed",
                approvedBy=principal.subject,
                error="platform_deployment_unavailable",
            )
            self.audit.record(
                principal,
                action="project.promotion.failed",
                resource_type="project_promotion",
                resource_id=promotion_id,
                outcome="failed",
                profiles=profiles,
                rationale=rationale,
                correlation_id=correlation_id,
                metadata={
                    "projectId": project_id,
                    "environment": environment,
                    "version": version_name,
                    "promotionAction": action,
                    "error": exc.__class__.__name__,
                },
            )
            raise ServiceUnavailableError(
                "platform deployment API unavailable",
                code="platform_deployment_unavailable",
            ) from None
        self.audit.record(
            principal,
            action="project.promotion.approved",
            resource_type="project_promotion",
            resource_id=promotion_id,
            outcome="success",
            profiles=profiles,
            rationale=rationale,
            correlation_id=correlation_id,
            metadata={
                "projectId": project_id,
                "environment": environment,
                "version": version_name,
                "promotionAction": action,
                "status": audit_status,
                "platformDeploymentId": updated.get("platformDeploymentId"),
                "planHash": updated.get("planHash"),
            },
        )
        return updated

    def reject_promotion(
        self,
        principal: Principal,
        project_id: str,
        promotion_id: str,
        rationale: str,
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        promotion = self.repository.get_project_promotion(promotion_id, project_id)
        if promotion is None:
            raise NotFoundError(f"promotion {promotion_id!r} not found")
        if promotion.get("status") != "pending_approval":
            raise ConflictError("promotion request is not pending approval")
        updated = self.repository.update_project_promotion(
            promotion_id, status="rejected", approvedBy=principal.subject
        )
        self.audit.record(
            principal,
            action="project.promotion.rejected",
            resource_type="project_promotion",
            resource_id=promotion_id,
            outcome="rejected",
            profiles=profiles,
            rationale=rationale,
            correlation_id=correlation_id,
            metadata={
                "projectId": project_id,
                "environment": promotion["environment"],
                "version": promotion.get("version"),
                "promotionAction": promotion["action"],
            },
        )
        return updated

    def list_promotions(self, project_id: str) -> list[dict[str, Any]]:
        return self.repository.list_project_promotions(project_id)
