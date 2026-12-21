# @arch-rel: REL-API-API-03
"""FastAPI application for the control-plane API.

# @arch-id: SYS-CONTROL-PLANE.CNT-API
# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG
# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI
# @arch-rel: REL-API-API-04
# @arch-rel: REL-API-API-05
# @arch-rel: REL-API-API-06
# @arch-rel: REL-GIT-API-01
# @arch-rel: REL-API-DATAPLATFORM-02
# @arch-rel: REL-API-DB-07
# @arch-rel: REL-API-API-07
# @arch-rel: REL-API-FORGE-01
# @arch-rel: REL-API-DATAPLATFORM-03

Provides:
- OIDC bearer authentication and security-group -> project-profile permissions;
- server-side authorization checks (the UI is only a projection);
- project, workspace, asset graph and optimistic version API;
- catalog/trust-card read model with explicit freshness, quality and health;
- Git project manifest sync, signed webhook intake and canvas PR export;
- deployment request and Flowable approval/workflow task endpoints;
- immutable audit records with initiator/executed-as attribution and redaction;
- OTLP logs, metrics and traces emitted fail-open for every request.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from urllib.parse import urlparse

import httpx
from fastapi import Body, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ... import __version__
from ...governance.contracts.validator import (
    ContractValidationError,
    ContractValidator,
    find_secret_like_fields,
)
from ...core.config import Settings
from ...core.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    PreconditionRequiredError,
    RepositoryUnavailableError,
    ServiceUnavailableError,
    ValidationError,
)
from ...delivery.deployer.adapters.database import UnityCatalogAdapter
from ...delivery.deployer.engine import DeploymentEngine
from ...delivery.deployer.targets import TargetSmokeValidator
from ...delivery.deployer.planner import DeterministicPlanner, report_definition_preview
from ...delivery.deployer.policy import DeploymentPolicy
from ...delivery.deployer.spbroker import HttpServicePrincipalBroker
from ...governance.trust import build_trust_card, filter_trust_cards, parse_timestamp
from ...delivery.git.provider import (
    HttpGitProviderClient,
    validate_commit_sha,
    validate_manifest_path,
)
from ...delivery.git.proposals import GitProposalService
from ...delivery.git.sync import GitSyncService
from ...delivery.platform.deployment import (
    HttpPlatformDeploymentClient,
    PromotionService,
)
from ...delivery.platform.ingestion import HttpDagsterIngestionRunner
from ...delivery.platform.source_connections import (
    PostgresSourceProbe,
    SourceConnectionService,
)
from ...identity.oidc import AuthError, OIDCVerifier, Principal
from ...identity.profiles import ProfileRegistry, load_profile_registry
from ...identity.rbac import Authorizer, PermissionDenied
from ...observability.audit import (
    AuditRecorder,
    AuditStore,
    JsonlAuditStore,
    MemoryAuditStore,
    redact_metadata,
)
from ...observability.telemetry import OTLPEmitter
from ...operations.readiness import ReadinessProbe
from ...operations.slo import load_operations_config
from ...persistence.repository import ControlPlaneRepository, PostgresRepository, utc_now
from ...secrets.broker import (
    HttpSecretBrokerClient,
    OidcClientCredentialsTokenSource,
    validate_secret_reference,
)
from ...governance.workflow.bpmn import validate_bpmn_xml
from ...governance.workflow.flowable import FlowableClient
from ...governance.workflow.service import WorkflowService

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{2,62}$")
CORRELATION_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
ASSET_KINDS = (
    "database",
    "stream",
    "logging",
    "report",
    "web_interface",
    "pipeline",
    "component",
    "agent_tool",
)
LIFECYCLE_STATUSES = ("draft", "published", "deprecated", "retired")
FRESHNESS_STATUSES = ("fresh", "stale", "unknown")
HEALTH_STATUSES = ("healthy", "degraded", "unhealthy", "unknown")
QUALITY_STATUSES = ("passing", "failing", "unknown")


def _correlation_id(request: Request) -> str | None:
    value = request.headers.get("x-correlation-id")
    if value and CORRELATION_RE.fullmatch(value):
        return value
    return None


def _validate_payload(
    payload: Any,
    *,
    allowed: set[str],
    required: set[str],
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ValidationError("request body must be a JSON object")
    errors: list[dict[str, str]] = []
    for key in sorted(set(payload) - allowed):
        errors.append(
            {"path": str(key), "message": "unknown field is not allowed"}
        )
    for key in sorted(required - set(payload)):
        errors.append({"path": key, "message": f"{key} is required"})
    if errors:
        raise ValidationError("invalid request payload", details=errors)
    return dict(payload)


def _validate_iso_timestamp(value: Any, path: str) -> list[dict[str, str]]:
    if value is None:
        return []
    if parse_timestamp(value) is None:
        return [
            {
                "path": path,
                "message": "must be an ISO 8601 timestamp with timezone",
            }
        ]
    return []


def _require_any_permission(
    authorizer: Authorizer,
    principal: Principal,
    permissions: tuple[str, ...],
):
    granted = authorizer.permissions_for(principal)
    if not any(permission in granted for permission in permissions):
        raise PermissionDenied(
            principal, authorizer.decision(principal, permissions[0])
        )
    return authorizer.profiles_for(principal)


def _required_profile_allowed(
    authorizer: Authorizer, principal: Principal, required_profile: Any
) -> bool:
    if not isinstance(required_profile, str):
        return False
    profile = authorizer.registry.profiles.get(required_profile)
    if profile is None:
        return False
    return profile.permissions <= authorizer.permissions_for(principal)


def _project_accessible(
    authorizer: Authorizer, principal: Principal, project: Mapping[str, Any]
) -> bool:
    return _required_profile_allowed(
        authorizer, principal, project.get("projectProfile")
    )


def _asset_visible(
    authorizer: Authorizer, principal: Principal, asset: Mapping[str, Any]
) -> bool:
    required = asset.get("projectProfile")
    if not _required_profile_allowed(authorizer, principal, required):
        return False
    discoverability = (asset.get("trust") or {}).get(
        "discoverability", "catalog"
    )
    if discoverability == "private":
        names = {profile.name for profile in authorizer.profiles_for(principal)}
        return required in names or "platform-admin" in names
    return True


def _require_repository(request: Request) -> ControlPlaneRepository:
    repository: ControlPlaneRepository | None = request.app.state.repository
    if repository is None:
        raise RepositoryUnavailableError()
    return repository


def _require_workflow(request: Request) -> WorkflowService:
    service: WorkflowService | None = request.app.state.workflow_service
    if service is None:
        raise ServiceUnavailableError(
            "workflow service is not configured", code="workflow_unavailable"
        )
    return service


def _require_git_sync(request: Request) -> GitSyncService:
    service: GitSyncService | None = request.app.state.git_sync_service
    if service is None:
        raise ServiceUnavailableError(
            "git sync service is not configured", code="git_sync_unavailable"
        )
    return service


def _validate_project_payload(
    payload: Any, registry: ProfileRegistry
) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"name", "owner", "projectProfile", "description", "deliveryMode"},
        required={"name", "owner", "projectProfile"},
    )
    errors: list[dict[str, str]] = []
    name = body.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        errors.append(
            {
                "path": "name",
                "message": "name must match ^[a-z][a-z0-9-]{2,62}$",
            }
        )
    owner = body.get("owner")
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 200:
        errors.append({"path": "owner", "message": "owner is required"})
    project_profile = body.get("projectProfile")
    if (
        not isinstance(project_profile, str)
        or project_profile not in registry.profiles
    ):
        errors.append(
            {
                "path": "projectProfile",
                "message": "projectProfile must be a known project profile",
            }
        )
    description = body.get("description")
    if description is not None and (
        not isinstance(description, str) or len(description) > 1000
    ):
        errors.append(
            {"path": "description", "message": "description is too long"}
        )
    delivery_mode = body.get("deliveryMode")
    if delivery_mode is not None and delivery_mode not in ("git-managed", "ui-managed"):
        errors.append(
            {
                "path": "deliveryMode",
                "message": "deliveryMode must be git-managed or ui-managed",
            }
        )
    if errors:
        raise ValidationError("invalid project payload", details=errors)
    return body


def _validate_workspace_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "name",
            "environment",
            "logicalIsolation",
            "deploymentTargetId",
        },
        required={"name", "environment", "logicalIsolation"},
    )
    errors: list[dict[str, str]] = []
    name = body.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        errors.append({"path": "name", "message": "invalid workspace name"})
    environment = body.get("environment")
    if not isinstance(environment, str) or not environment.strip() or len(environment) > 120:
        errors.append(
            {"path": "environment", "message": "environment is required"}
        )
    if not isinstance(body.get("logicalIsolation"), bool):
        errors.append(
            {
                "path": "logicalIsolation",
                "message": "logicalIsolation must be a boolean",
            }
        )
    target = body.get("deploymentTargetId")
    if target is not None and (
        not isinstance(target, str) or not target.strip() or len(target) > 200
    ):
        errors.append(
            {
                "path": "deploymentTargetId",
                "message": "deploymentTargetId must be a non-empty string",
            }
        )
    if errors:
        raise ValidationError("invalid workspace payload", details=errors)
    return body


TARGET_KINDS = ("logical", "compose", "kubernetes", "managed")
TARGET_CAPABILITIES = (
    "database",
    "stream",
    "logging",
    "report",
    "web_interface",
    "pipeline",
    "component",
    "agent_tool",
)
CLASSIFICATION_RANK = {
    "public": 0,
    "internal": 1,
    "confidential": 2,
    "restricted": 3,
}
SECRET_KEY_RE = re.compile(
    r"(password|secret|token|credential|api[_-]?key|private[_-]?key|authorization)",
    re.IGNORECASE,
)


def _contains_secret_like(value: Any) -> bool:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if SECRET_KEY_RE.search(str(key)):
                return True
            if _contains_secret_like(item):
                return True
    elif isinstance(value, list):
        return any(_contains_secret_like(item) for item in value)
    elif isinstance(value, str) and value.startswith("Bearer "):
        return True
    return False


def _validate_target_payload(
    payload: Any, *, partial: bool = False
) -> dict[str, Any]:
    allowed = {
        "name",
        "kind",
        "region",
        "capabilities",
        "credentialsRef",
        "configuration",
        "quotas",
        "networkPolicy",
    }
    required = set() if partial else {"name", "kind"}
    body = _validate_payload(payload, allowed=allowed, required=required)
    errors: list[dict[str, str]] = []
    if "name" in body and (
        not isinstance(body["name"], str) or not NAME_RE.fullmatch(body["name"])
    ):
        errors.append({"path": "name", "message": "invalid deployment target name"})
    if "kind" in body and body["kind"] not in TARGET_KINDS:
        errors.append(
            {
                "path": "kind",
                "message": f"kind must be one of {', '.join(TARGET_KINDS)}",
            }
        )
    if "region" in body and (
        not isinstance(body["region"], str)
        or not body["region"].strip()
        or len(body["region"]) > 100
    ):
        errors.append({"path": "region", "message": "region is invalid"})
    if "capabilities" in body:
        capabilities = body["capabilities"]
        if (
            not isinstance(capabilities, list)
            or not capabilities
            or any(item not in TARGET_CAPABILITIES for item in capabilities)
        ):
            errors.append(
                {
                    "path": "capabilities",
                    "message": "capabilities must be a non-empty list of known asset kinds",
                }
            )
    if "credentialsRef" in body and body["credentialsRef"] is not None:
        ref = body["credentialsRef"]
        if not isinstance(ref, str) or not ref.startswith("secret://"):
            errors.append(
                {
                    "path": "credentialsRef",
                    "message": "credentialsRef must be a secret:// reference",
                }
            )
    configuration = body.get("configuration")
    if "configuration" in body and not isinstance(configuration, Mapping):
        errors.append(
            {"path": "configuration", "message": "configuration must be an object"}
        )
    elif isinstance(configuration, Mapping) and _contains_secret_like(configuration):
        errors.append(
            {
                "path": "configuration",
                "message": "inline secrets are not allowed in target configuration",
            }
        )
    if "quotas" in body:
        quotas = body["quotas"]
        if not isinstance(quotas, Mapping):
            errors.append({"path": "quotas", "message": "quotas must be an object"})
        elif "maxAssets" in quotas and (
            isinstance(quotas["maxAssets"], bool)
            or not isinstance(quotas["maxAssets"], int)
            or not 1 <= quotas["maxAssets"] <= 10000
        ):
            errors.append(
                {"path": "quotas.maxAssets", "message": "maxAssets must be between 1 and 10000"}
            )
    if "networkPolicy" in body:
        policy = body["networkPolicy"]
        if not isinstance(policy, Mapping):
            errors.append(
                {"path": "networkPolicy", "message": "networkPolicy must be an object"}
            )
        else:
            if "isolated" in policy and not isinstance(policy["isolated"], bool):
                errors.append(
                    {"path": "networkPolicy.isolated", "message": "isolated must be boolean"}
                )
            if "allowedEgress" in policy and (
                not isinstance(policy["allowedEgress"], list)
                or not all(isinstance(item, str) for item in policy["allowedEgress"])
            ):
                errors.append(
                    {
                        "path": "networkPolicy.allowedEgress",
                        "message": "allowedEgress must be an array of strings",
                    }
                )
    if errors:
        raise ValidationError("invalid deployment target payload", details=errors)
    if "kind" in body and "capabilities" not in body:
        body["capabilities"] = list(TARGET_CAPABILITIES)
    return body


def _validate_cross_workspace_link_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "assetId",
            "targetAssetId",
            "role",
            "protocol",
            "dataClassification",
            "rationale",
        },
        required={
            "assetId",
            "targetAssetId",
            "role",
            "dataClassification",
            "rationale",
        },
    )
    errors: list[dict[str, str]] = []
    for field in ("assetId", "targetAssetId"):
        if not isinstance(body.get(field), str) or not body[field].strip():
            errors.append({"path": field, "message": f"{field} is required"})
    if body.get("role") not in ("source", "destination"):
        errors.append({"path": "role", "message": "role must be source or destination"})
    if body.get("dataClassification") not in CLASSIFICATION_RANK:
        errors.append(
            {"path": "dataClassification", "message": "invalid data classification"}
        )
    rationale = body.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
        errors.append({"path": "rationale", "message": "rationale is required"})
    protocol = body.get("protocol")
    if protocol is not None and (
        not isinstance(protocol, str) or not protocol.strip() or len(protocol) > 200
    ):
        errors.append({"path": "protocol", "message": "protocol is invalid"})
    if errors:
        raise ValidationError("invalid cross-workspace link payload", details=errors)
    body["rationale"] = body["rationale"].strip()
    return body


def _validate_snapshot_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "assetId",
            "id",
            "observedAt",
            "sourceTimestamp",
            "sourceSystem",
            "lastSuccessfulRun",
            "qualityStatus",
            "healthStatus",
            "runtimeUpstream",
            "checks",
            "metadata",
        },
        required={"assetId", "observedAt"},
    )
    errors: list[dict[str, str]] = []
    if not isinstance(body.get("assetId"), str) or not body["assetId"].strip():
        errors.append(
            {"path": "assetId", "message": "assetId is required"}
        )
    for field in ("observedAt", "sourceTimestamp", "lastSuccessfulRun"):
        errors.extend(_validate_iso_timestamp(body.get(field), field))
    quality = body.get("qualityStatus")
    if quality is not None and quality not in QUALITY_STATUSES:
        errors.append(
            {
                "path": "qualityStatus",
                "message": f"qualityStatus must be one of {', '.join(QUALITY_STATUSES)}",
            }
        )
    health = body.get("healthStatus")
    if health is not None and health not in HEALTH_STATUSES:
        errors.append(
            {
                "path": "healthStatus",
                "message": f"healthStatus must be one of {', '.join(HEALTH_STATUSES)}",
            }
        )
    upstream = body.get("runtimeUpstream")
    if upstream is not None and (
        not isinstance(upstream, list)
        or not all(isinstance(item, str) for item in upstream)
    ):
        errors.append(
            {
                "path": "runtimeUpstream",
                "message": "runtimeUpstream must be an array of strings",
            }
        )
    checks = body.get("checks")
    if checks is not None and not isinstance(checks, list):
        errors.append(
            {"path": "checks", "message": "checks must be an array"}
        )
    metadata = body.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        errors.append(
            {"path": "metadata", "message": "metadata must be an object"}
        )
    for finding in find_secret_like_fields(body, ""):
        errors.append(finding)
    if errors:
        raise ValidationError("invalid trust snapshot", details=errors)
    if isinstance(body.get("metadata"), dict):
        body["metadata"] = redact_metadata(body["metadata"])
    return body


def _validate_deployment_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"action", "targetRevision", "rationale"},
        required={"action"},
    )
    errors: list[dict[str, str]] = []
    action = body.get("action")
    if action not in ("plan", "apply", "rollback"):
        errors.append(
            {
                "path": "action",
                "message": "action must be plan, apply or rollback",
            }
        )
    target_revision = body.get("targetRevision")
    if target_revision is not None and (
        not isinstance(target_revision, str) or len(target_revision) > 512
    ):
        errors.append(
            {"path": "targetRevision", "message": "targetRevision is invalid"}
        )
    rationale = body.get("rationale")
    if rationale is not None and (
        not isinstance(rationale, str) or len(rationale) > 1000
    ):
        errors.append(
            {"path": "rationale", "message": "rationale is too long"}
        )
    if errors:
        raise ValidationError("invalid deployment request", details=errors)
    return body


def _validate_service_principal_payload(
    payload: Any, registry: ProfileRegistry
) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"name", "purpose", "projectProfile"},
        required={"name", "purpose", "projectProfile"},
    )
    errors: list[dict[str, str]] = []
    name = body.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        errors.append(
            {
                "path": "name",
                "message": "name must match ^[a-z][a-z0-9-]{2,62}$",
            }
        )
    purpose = body.get("purpose")
    if purpose not in ("deploy", "runtime", "serve", "custom"):
        errors.append(
            {
                "path": "purpose",
                "message": "purpose must be one of deploy, runtime, serve, custom",
            }
        )
    project_profile = body.get("projectProfile")
    if not isinstance(project_profile, str) or project_profile not in registry.profiles:
        errors.append(
            {
                "path": "projectProfile",
                "message": "projectProfile must be a known project profile",
            }
        )
    if errors:
        raise ValidationError(
            "invalid service principal payload", details=errors
        )
    return body


OPERATIONS_BREAK_GLASS_SCOPES = (
    "read_only_diagnostics",
    "platform_admin_emergency",
)
ROTATION_TYPES = ("secret", "key")
DRILL_KINDS = ("backup", "restore_drill", "chaos_drill")
DRILL_STATUSES = ("completed", "failed")


def _validate_rationale(body: Mapping[str, Any], *, field: str = "rationale") -> str:
    rationale = body.get(field)
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
        raise ValidationError(
            "rationale is required",
            details=[{"path": field, "message": "rationale is required"}],
        )
    return rationale.strip()


def _validate_break_glass_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"rationale", "scope", "durationMinutes"},
        required={"rationale"},
    )
    scope = body.get("scope", "read_only_diagnostics")
    errors: list[dict[str, str]] = []
    if scope not in OPERATIONS_BREAK_GLASS_SCOPES:
        errors.append(
            {
                "path": "scope",
                "message": f"scope must be one of {', '.join(OPERATIONS_BREAK_GLASS_SCOPES)}",
            }
        )
    duration = body.get("durationMinutes", 60)
    if (
        isinstance(duration, bool)
        or not isinstance(duration, int)
        or not 5 <= duration <= 240
    ):
        errors.append(
            {
                "path": "durationMinutes",
                "message": "durationMinutes must be an integer between 5 and 240",
            }
        )
    rationale = body.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
        errors.append({"path": "rationale", "message": "rationale is required"})
    if errors:
        raise ValidationError("invalid break-glass payload", details=errors)
    return {
        "rationale": rationale.strip(),
        "scope": scope,
        "durationMinutes": duration,
    }


def _validate_rationale_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload, allowed={"rationale"}, required={"rationale"}
    )
    return {"rationale": _validate_rationale(body)}


def _validate_rotation_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"secretRef", "rotationType", "rationale", "metadata"},
        required={"secretRef", "rotationType", "rationale"},
    )
    errors: list[dict[str, str]] = []
    secret_ref = body.get("secretRef")
    if (
        not isinstance(secret_ref, str)
        or not secret_ref.startswith("secret://")
        or len(secret_ref) > 500
        or any(char.isspace() for char in secret_ref)
    ):
        errors.append(
            {
                "path": "secretRef",
                "message": "secretRef must be a secret:// reference",
            }
        )
    if body.get("rotationType") not in ROTATION_TYPES:
        errors.append(
            {
                "path": "rotationType",
                "message": "rotationType must be secret or key",
            }
        )
    rationale = body.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
        errors.append({"path": "rationale", "message": "rationale is required"})
    metadata = body.get("metadata")
    if metadata is not None:
        if not isinstance(metadata, Mapping):
            errors.append(
                {"path": "metadata", "message": "metadata must be an object"}
            )
        elif _contains_secret_like(metadata):
            errors.append(
                {
                    "path": "metadata",
                    "message": "inline secrets are not allowed in operational metadata",
                }
            )
    if errors:
        raise ValidationError("invalid rotation payload", details=errors)
    return {
        "secretRef": secret_ref,
        "rotationType": body["rotationType"],
        "rationale": rationale.strip(),
        "metadata": dict(metadata or {}),
    }


def _validate_drill_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"kind", "status", "rationale", "metadata"},
        required={"kind", "status", "rationale"},
    )
    errors: list[dict[str, str]] = []
    if body.get("kind") not in DRILL_KINDS:
        errors.append(
            {
                "path": "kind",
                "message": f"kind must be one of {', '.join(DRILL_KINDS)}",
            }
        )
    if body.get("status") not in DRILL_STATUSES:
        errors.append(
            {
                "path": "status",
                "message": f"status must be one of {', '.join(DRILL_STATUSES)}",
            }
        )
    rationale = body.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
        errors.append({"path": "rationale", "message": "rationale is required"})
    metadata = body.get("metadata")
    if metadata is not None:
        if not isinstance(metadata, Mapping):
            errors.append(
                {"path": "metadata", "message": "metadata must be an object"}
            )
        elif _contains_secret_like(metadata):
            errors.append(
                {
                    "path": "metadata",
                    "message": "inline secrets are not allowed in operational metadata",
                }
            )
    if errors:
        raise ValidationError("invalid drill payload", details=errors)
    return {
        "kind": body["kind"],
        "status": body["status"],
        "rationale": rationale.strip(),
        "metadata": dict(metadata or {}),
    }


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


PROPOSAL_PROVIDERS = ("github", "gitlab", "generic", "forgejo", "gitea")
DELIVERY_MODES = ("git-managed", "ui-managed")
PROMOTION_ENVIRONMENTS = ("develop", "uat", "production")


def _validate_repository_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "provider",
            "repository",
            "manifestPath",
            "defaultBranch",
            "credentialsRef",
            "deliveryMode",
        },
        required={"provider", "repository", "manifestPath"},
    )
    errors: list[dict[str, str]] = []
    if body.get("provider") not in PROPOSAL_PROVIDERS:
        errors.append(
            {"path": "provider", "message": "provider must be a supported Git provider"}
        )
    repository = body.get("repository")
    if (
        not isinstance(repository, str)
        or not repository.strip()
        or len(repository) > 200
        or any(char.isspace() for char in repository)
        or ".." in repository
    ):
        errors.append({"path": "repository", "message": "repository is invalid"})
    try:
        validate_manifest_path(body.get("manifestPath"))
    except ValidationError as exc:
        errors.extend(exc.details or [])
    default_branch = body.get("defaultBranch")
    if default_branch is not None and (
        not isinstance(default_branch, str)
        or not default_branch.strip()
        or len(default_branch) > 200
    ):
        errors.append({"path": "defaultBranch", "message": "defaultBranch is invalid"})
    credentials_ref = body.get("credentialsRef")
    if credentials_ref is not None:
        if not isinstance(credentials_ref, str) or any(
            char.isspace() for char in credentials_ref
        ):
            errors.append(
                {
                    "path": "credentialsRef",
                    "message": "credentialsRef must be a secret:// reference",
                }
            )
        else:
            try:
                validate_secret_reference(credentials_ref)
            except ValidationError as exc:
                errors.extend(exc.details or [])
    if body.get("deliveryMode") is not None and body.get("deliveryMode") not in DELIVERY_MODES:
        errors.append(
            {"path": "deliveryMode", "message": "deliveryMode must be git-managed or ui-managed"}
        )
    if errors:
        raise ValidationError("invalid repository binding payload", details=errors)
    return body


def _validate_proposal_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"title", "body", "branch", "base", "baseCommitSha"},
        required={"title"},
    )
    errors: list[dict[str, str]] = []
    title = body.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 300:
        errors.append({"path": "title", "message": "title is required"})
    if "body" in body and (
        not isinstance(body["body"], str) or len(body["body"]) > 5000
    ):
        errors.append({"path": "body", "message": "body must be a short string"})
    for field in ("branch", "base"):
        if field in body and (
            not isinstance(body[field], str)
            or not body[field].strip()
            or len(body[field]) > 200
        ):
            errors.append({"path": field, "message": f"{field} is invalid"})
    if "baseCommitSha" in body:
        try:
            validate_commit_sha(body["baseCommitSha"], field="baseCommitSha")
        except ValidationError as exc:
            errors.extend(exc.details or [])
    if errors:
        raise ValidationError("invalid proposal payload", details=errors)
    return body


def _validate_version_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"sourceEnvironment", "rationale"},
        required=set(),
    )
    source = body.get("sourceEnvironment")
    if source is not None and (
        not isinstance(source, str) or not source.strip() or len(source) > 120
    ):
        raise ValidationError("sourceEnvironment is invalid")
    rationale = body.get("rationale")
    if rationale is not None and (
        not isinstance(rationale, str) or len(rationale) > 1000
    ):
        raise ValidationError("rationale is too long")
    return body


def _validate_promotion_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "version",
            "environment",
            "sourceEnvironment",
            "action",
            "rationale",
        },
        required={"environment", "action", "rationale"},
    )
    errors: list[dict[str, str]] = []
    if body.get("environment") not in PROMOTION_ENVIRONMENTS:
        errors.append(
            {
                "path": "environment",
                "message": "environment must be develop, uat or production",
            }
        )
    if body.get("action") not in ("apply", "rollback"):
        errors.append({"path": "action", "message": "action must be apply or rollback"})
    rationale = body.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 1000:
        errors.append({"path": "rationale", "message": "rationale is required"})
    version = body.get("version")
    if version is not None and (
        not isinstance(version, str) or not version.strip() or len(version) > 64
    ):
        errors.append({"path": "version", "message": "version is invalid"})
    source_environment = body.get("sourceEnvironment")
    if source_environment is not None and (
        not isinstance(source_environment, str) or not source_environment.strip()
    ):
        errors.append(
            {"path": "sourceEnvironment", "message": "sourceEnvironment is invalid"}
        )
    if errors:
        raise ValidationError("invalid promotion payload", details=errors)
    return body


SOURCE_ENGINES = ("postgresql",)
TRANSFORMATION_TARGETS = ("silver", "gold")
TRANSFORMATION_JOBS = {
    "silver": "zava_silver_transformation",
    "gold": "zava_gold_transformation",
}


def _validate_source_connection_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "name",
            "engine",
            "host",
            "port",
            "database",
            "schema",
            "username",
            "secretRef",
        },
        required={
            "name",
            "engine",
            "host",
            "port",
            "database",
            "schema",
            "username",
            "secretRef",
        },
    )
    errors: list[dict[str, str]] = []
    name = body.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        errors.append(
            {
                "path": "name",
                "message": "name must match ^[a-z][a-z0-9-]{2,62}$",
            }
        )
    engine = body.get("engine")
    if engine not in SOURCE_ENGINES:
        errors.append(
            {
                "path": "engine",
                "message": f"engine must be one of {', '.join(SOURCE_ENGINES)}",
            }
        )
    host = body.get("host")
    if (
        not isinstance(host, str)
        or not host.strip()
        or len(host) > 255
        or any(char.isspace() for char in host)
    ):
        errors.append({"path": "host", "message": "host is invalid"})
    port = body.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        errors.append({"path": "port", "message": "port must be between 1 and 65535"})
    for field, limit in (("database", 128), ("schema", 128), ("username", 128)):
        value = body.get(field)
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > limit
            or any(char.isspace() for char in value)
        ):
            errors.append({"path": field, "message": f"{field} is invalid"})
    secret_ref = body.get("secretRef")
    if (
        not isinstance(secret_ref, str)
        or len(secret_ref) > 500
        or any(char.isspace() for char in secret_ref)
    ):
        errors.append(
            {
                "path": "secretRef",
                "message": "secretRef must be a secret:// reference",
            }
        )
    else:
        try:
            validate_secret_reference(secret_ref)
        except ValidationError as exc:
            errors.extend(exc.details or [])
    if errors:
        raise ValidationError("invalid source connection payload", details=errors)
    return body


def _reconcile_run_history(
    request: Request,
    runs: list[dict[str, Any]],
    kind: str,
) -> list[dict[str, Any]]:
    runner = getattr(request.app.state, "ingestion_runner", None)
    lookup = getattr(runner, "run_status", None)
    if not callable(lookup):
        return runs
    repo = _require_repository(request)
    update = (
        repo.update_ingestion_run
        if kind == "ingestion"
        else repo.update_transformation_run
    )
    refreshed: list[dict[str, Any]] = []
    for run in runs:
        current = run.get("status")
        dagster_run_id = run.get("dagsterRunId")
        if (
            current in ("triggered", "running")
            and isinstance(dagster_run_id, str)
            and dagster_run_id
        ):
            try:
                next_status = lookup(dagster_run_id)
            except Exception:  # noqa: BLE001 - history reads fail open
                next_status = None
            if (
                next_status in ("triggered", "running", "success", "failed")
                and next_status != current
            ):
                fields: dict[str, Any] = {"status": next_status}
                if next_status == "failed":
                    fields["error"] = "Dagster run failed"
                elif next_status == "success":
                    fields["error"] = None
                run = update(run["id"], **fields)
        refreshed.append(run)
    return refreshed


def _validate_transformation_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"target", "rationale"},
        required={"target"},
    )
    errors: list[dict[str, str]] = []
    if body.get("target") not in TRANSFORMATION_TARGETS:
        errors.append(
            {
                "path": "target",
                "message": "target must be silver or gold",
            }
        )
    rationale = body.get("rationale")
    if rationale is not None and (
        not isinstance(rationale, str) or len(rationale) > 1000
    ):
        errors.append(
            {"path": "rationale", "message": "rationale is too long"}
        )
    if errors:
        raise ValidationError("invalid transformation payload", details=errors)
    return body


def _validate_report_validation_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={
            "id",
            "name",
            "configuration",
            "contract",
            "owner",
            "classification",
            "schemaVersion",
            "projectProfile",
            "servicePrincipal",
        },
        required={"configuration"},
    )
    if not isinstance(body.get("configuration"), Mapping):
        raise ValidationError(
            "invalid report validation payload",
            details=[
                {
                    "path": "configuration",
                    "message": "configuration must be an object",
                }
            ],
        )
    return body


def _validate_ingestion_payload(payload: Any) -> dict[str, Any]:
    body = _validate_payload(
        payload,
        allowed={"rationale"},
        required=set(),
    )
    rationale = body.get("rationale")
    if rationale is not None and (
        not isinstance(rationale, str) or len(rationale) > 1000
    ):
        raise ValidationError(
            "rationale is too long",
            details=[{"path": "rationale", "message": "rationale is too long"}],
        )
    return body


def create_app(
    settings: Settings | None = None,
    *,
    verifier: OIDCVerifier | None = None,
    profile_registry: ProfileRegistry | None = None,
    audit_store: AuditStore | None = None,
    telemetry: OTLPEmitter | None = None,
    repository: ControlPlaneRepository | None = None,
    flowable_client: FlowableClient | None = None,
    git_provider_client: Any | None = None,
    contract_validator: ContractValidator | None = None,
    deployment_engine: Any | None = None,
    secret_broker: Any | None = None,
    oidc_token_transport: httpx.BaseTransport | None = None,
    target_validator: Any | None = None,
    readiness_probe: Any | None = None,
    platform_deployment_client: Any | None = None,
    source_probe: Any | None = None,
    ingestion_runner: Any | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    registry = profile_registry or load_profile_registry(
        settings.project_profiles_path
    )
    verifier = verifier or OIDCVerifier(
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
        jwks_url=settings.oidc_jwks_url,
        algorithms=settings.oidc_algorithms,
        groups_claim=settings.oidc_groups_claim,
        leeway_seconds=settings.oidc_leeway_seconds,
    )
    authorizer = Authorizer(registry)
    if audit_store is None:
        audit_store = (
            JsonlAuditStore(settings.audit_log_path)
            if settings.audit_log_path
            else MemoryAuditStore()
        )
    emitter = telemetry or OTLPEmitter(
        service=settings.service_name,
        arch_id=settings.arch_id,
        endpoint=settings.otel_endpoint,
        timeout=settings.otel_timeout_seconds,
    )
    audit = AuditRecorder(
        audit_store,
        service=settings.service_name,
        environment=settings.environment,
        telemetry=emitter,
    )
    if repository is None and settings.database_url:
        repository = PostgresRepository(settings.database_url)
    validator = contract_validator or ContractValidator()
    if repository is not None and flowable_client is None:
        if settings.flowable_process_api_url and settings.flowable_external_api_url:
            flowable_client = FlowableClient(
                process_api_url=settings.flowable_process_api_url,
                external_api_url=settings.flowable_external_api_url,
                username=settings.flowable_username,
                password=settings.flowable_password,
                timeout=settings.flowable_timeout_seconds,
            )
    if secret_broker is None and settings.secret_broker_url:
        broker_token_source = OidcClientCredentialsTokenSource(
            token_url=settings.oidc_token_url,
            client_id=settings.platform_deployment_client_id,
            client_secret=settings.platform_deployment_client_secret,
            transport=oidc_token_transport,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
        secret_broker = HttpSecretBrokerClient(
            base_url=settings.secret_broker_url,
            timeout=settings.deployment_adapter_timeout_seconds,
            auth_token=broker_token_source.token,
        )
    if source_probe is None and secret_broker is not None:
        source_probe = PostgresSourceProbe(secret_broker)
    source_connection_service: SourceConnectionService | None = None
    if repository is not None:
        source_connection_service = SourceConnectionService(repository, source_probe)
    if ingestion_runner is None and settings.dagster_graphql_url:
        ingestion_runner = HttpDagsterIngestionRunner(
            base_url=settings.dagster_graphql_url,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
    if repository is not None and git_provider_client is None:
        git_provider_client = HttpGitProviderClient(
            github_api_url=settings.git_github_api_url,
            gitlab_api_url=settings.git_gitlab_api_url,
            generic_api_url=settings.git_generic_api_url,
            forgejo_api_url=settings.git_forgejo_api_url,
            gitea_api_url=settings.git_gitea_api_url,
            timeout=settings.git_provider_timeout_seconds,
            secret_broker=secret_broker,
        )
    if repository is not None and deployment_engine is None:
        deployment_engine = DeploymentEngine(
            repository,
            planner=DeterministicPlanner(),
            policy=DeploymentPolicy(),
            adapter=UnityCatalogAdapter(
                base_url=settings.unity_catalog_url,
                iceberg_url=settings.unity_catalog_iceberg_url or None,
                token_exchange_url=settings.unity_catalog_token_exchange_url,
                timeout=settings.deployment_adapter_timeout_seconds,
            ),
            broker=HttpServicePrincipalBroker(
                token_url=settings.oidc_token_url,
                timeout=settings.deployment_adapter_timeout_seconds,
                secret_broker=secret_broker,
            ),
            audit=audit,
            telemetry=emitter,
            lease_seconds=settings.deployment_lease_seconds,
            max_attempts=settings.deployment_max_attempts,
        )
    workflow_service: WorkflowService | None = None
    if repository is not None and flowable_client is not None:
        workflow_service = WorkflowService(
            repository,
            flowable_client,
            audit,
            authorizer=authorizer,
            service=settings.service_name,
            environment=settings.environment,
        )
        if deployment_engine is not None and getattr(
            deployment_engine, "workflow_service", None
        ) is None:
            try:
                deployment_engine.workflow_service = workflow_service
            except Exception:  # noqa: BLE001 - injected test engines may be immutable
                pass
    git_sync_service: GitSyncService | None = None
    if repository is not None and git_provider_client is not None:
        git_sync_service = GitSyncService(
            repository,
            git_provider_client,
            validator,
            audit,
            authorizer=authorizer,
            webhook_secret=settings.git_webhook_secret,
            webhook_secret_previous=settings.git_webhook_secret_previous,
            service=settings.service_name,
            environment=settings.environment,
        )
    git_proposal_service: GitProposalService | None = None
    if repository is not None and git_provider_client is not None:
        git_proposal_service = GitProposalService(
            repository,
            git_provider_client,
            validator,
            audit,
            authorizer=authorizer,
            service=settings.service_name,
            environment=settings.environment,
        )
    if platform_deployment_client is None and settings.platform_deployment_api_url:
        platform_deployment_client = HttpPlatformDeploymentClient(
            base_url=settings.platform_deployment_api_url,
            token_url=settings.oidc_token_url,
            client_id=settings.platform_deployment_client_id,
            client_secret=settings.platform_deployment_client_secret,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
    promotion_service: PromotionService | None = None
    if repository is not None:
        promotion_service = PromotionService(
            repository,
            platform_deployment_client,
            audit,
            authorizer=authorizer,
        )

    target_validator = target_validator or TargetSmokeValidator(
        portainer_url=settings.portainer_url,
        portainer_username=settings.portainer_username,
        portainer_password=settings.portainer_password,
        timeout=settings.deployment_adapter_timeout_seconds,
    )
    operations_config = load_operations_config(settings.operations_config_dir)
    readiness_probe = readiness_probe or ReadinessProbe(
        repository=repository,
        workflow_client=flowable_client,
        verifier=verifier,
        service=settings.service_name,
        version=__version__,
        environment=settings.environment,
    )

    app = FastAPI(
        title="Alembic Control Plane API",
        version=__version__,
        description=(
            "Control-plane API: OIDC identity, security-group/project-profile "
            "authorization, governed asset/catalog/trust model, Git manifest "
            "sync and Flowable workflow tasks with audit and OTLP telemetry."
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "If-Match",
            "X-Correlation-ID",
            "Accept",
        ],
        expose_headers=["ETag"],
    )
    app.state.settings = settings
    app.state.oidc_token_transport = oidc_token_transport
    app.state.verifier = verifier
    app.state.profile_registry = registry
    app.state.authorizer = authorizer
    app.state.audit_store = audit_store
    app.state.audit = audit
    app.state.telemetry = emitter
    app.state.repository = repository
    app.state.contract_validator = validator
    app.state.flowable_client = flowable_client
    app.state.git_provider_client = git_provider_client
    app.state.workflow_service = workflow_service
    app.state.target_validator = target_validator
    app.state.operations_config = operations_config
    app.state.readiness_probe = readiness_probe
    app.state.git_sync_service = git_sync_service
    app.state.git_proposal_service = git_proposal_service
    app.state.promotion_service = promotion_service
    app.state.deployment_engine = deployment_engine
    app.state.secret_broker = secret_broker
    app.state.source_connection_service = source_connection_service
    app.state.ingestion_runner = ingestion_runner
    emitter.attach_fastapi(app)

    async def current_principal(
        request: Request,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> Principal:
        return request.app.state.verifier.authenticate_header(authorization)

    @app.exception_handler(AuthError)
    async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
        if isinstance(exc, PermissionDenied):
            try:
                request.app.state.audit.record(
                    exc.principal,
                    action="authorization.denied",
                    resource_type="permission",
                    resource_id=exc.decision.permission,
                    outcome="denied",
                    profiles=exc.decision.profiles,
                    rationale=exc.detail,
                )
            except Exception:  # noqa: BLE001 - audit failure must not leak auth details
                pass
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else {}
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.detail}},
            headers=headers,
        )

    @app.exception_handler(DomainError)
    async def domain_error_handler(
        request: Request, exc: DomainError
    ) -> JSONResponse:
        error: dict[str, Any] = {"code": exc.code, "message": exc.detail}
        if exc.details is not None:
            error["details"] = exc.details
        return JSONResponse(
            status_code=exc.status_code, content={"error": error}
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "path": ".".join(str(part) for part in item.get("loc", [])),
                "message": str(item.get("msg", "invalid value")),
            }
            for item in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "request validation failed",
                    "details": details,
                }
            },
        )

    @app.get("/health")
    def health(request: Request) -> dict[str, Any]:
        current: Settings = request.app.state.settings
        return {
            "status": "ok",
            "service": current.service_name,
            "version": __version__,
            "environment": current.environment,
        }

    @app.get("/ready")
    def readiness(request: Request) -> JSONResponse:
        result = request.app.state.readiness_probe.check()
        is_ready = bool(result.get("ready", result.get("status") == "ok"))
        return JSONResponse(
            status_code=200 if is_ready else 503,
            content=result,
        )

    @app.get("/api/v1/operations/status")
    def operations_status(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "operations.read")
        repo = _require_repository(request)
        current: Settings = request.app.state.settings
        readiness_result = request.app.state.readiness_probe.check()
        ready = bool(
            readiness_result.get(
                "ready", readiness_result.get("status") == "ok"
            )
        )
        now = datetime.now(timezone.utc)
        workers: list[dict[str, Any]] = []
        for heartbeat in repo.list_worker_heartbeats():
            last_seen = _parse_iso_datetime(heartbeat.get("lastSeenAt"))
            age_seconds = (
                max(0.0, (now - last_seen).total_seconds())
                if last_seen is not None
                else None
            )
            stale = (
                age_seconds is None
                or age_seconds > current.worker_heartbeat_stale_seconds
            )
            workers.append(
                {
                    **heartbeat,
                    "stale": stale,
                    "ageSeconds": (
                        round(age_seconds, 3) if age_seconds is not None else None
                    ),
                }
            )
        config = request.app.state.operations_config
        return {
            "ready": ready,
            "checkedAt": readiness_result.get("checkedAt"),
            "owner": config["owner"],
            "slos": config["slos"],
            "alerts": config["alerts"],
            "workers": workers,
            "recentActions": repo.list_operational_actions(limit=20),
        }

    @app.post("/api/v1/operations/break-glass", status_code=201)
    def activate_break_glass(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "operations.manage")
        body = _validate_break_glass_payload(payload)
        repo = _require_repository(request)
        expires_at = (
            datetime.now(timezone.utc)
            + timedelta(minutes=body["durationMinutes"])
        ).isoformat().replace("+00:00", "Z")
        action = repo.record_operational_action(
            kind="break_glass",
            status="active",
            actor_subject=principal.subject,
            rationale=body["rationale"],
            metadata={
                "scope": body["scope"],
                "durationMinutes": body["durationMinutes"],
            },
            expires_at=expires_at,
        )
        request.app.state.audit.record(
            principal,
            action="operations.break_glass.activated",
            resource_type="operational_action",
            resource_id=action["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=body["rationale"],
            correlation_id=_correlation_id(request),
            metadata={
                "actionId": action["id"],
                "kind": "break_glass",
                "scope": body["scope"],
                "durationMinutes": body["durationMinutes"],
                "expiresAt": expires_at,
            },
        )
        return action

    @app.post("/api/v1/operations/break-glass/{actionId}/close")
    def close_break_glass(
        actionId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "operations.manage")
        body = _validate_rationale_payload(payload)
        repo = _require_repository(request)
        action = repo.get_operational_action(actionId)
        if action is None or action.get("kind") != "break_glass":
            raise NotFoundError(
                f"break-glass activation {actionId!r} not found"
            )
        if action.get("status") != "active":
            raise ConflictError("break-glass activation is not active")
        closed = repo.close_operational_action(
            actionId, closed_by=principal.subject
        )
        request.app.state.audit.record(
            principal,
            action="operations.break_glass.closed",
            resource_type="operational_action",
            resource_id=actionId,
            outcome="success",
            profiles=decision.profiles,
            rationale=body["rationale"],
            correlation_id=_correlation_id(request),
            metadata={
                "actionId": actionId,
                "kind": "break_glass",
                "status": "closed",
            },
        )
        return closed

    @app.post("/api/v1/operations/rotations", status_code=201)
    def record_secret_rotation(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "operations.manage")
        body = _validate_rotation_payload(payload)
        repo = _require_repository(request)
        metadata = {
            **body["metadata"],
            "secretRef": body["secretRef"],
            "rotationType": body["rotationType"],
        }
        action = repo.record_operational_action(
            kind="secret_rotation",
            status="completed",
            actor_subject=principal.subject,
            rationale=body["rationale"],
            metadata=metadata,
        )
        request.app.state.audit.record(
            principal,
            action="operations.secret_rotation.recorded",
            resource_type="operational_action",
            resource_id=action["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=body["rationale"],
            correlation_id=_correlation_id(request),
            metadata={
                "actionId": action["id"],
                "kind": "secret_rotation",
                "reference": body["secretRef"],
                "rotationType": body["rotationType"],
            },
        )
        return action

    @app.post("/api/v1/operations/drills", status_code=201)
    def record_recovery_drill(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "operations.manage")
        body = _validate_drill_payload(payload)
        repo = _require_repository(request)
        action = repo.record_operational_action(
            kind=body["kind"],
            status=body["status"],
            actor_subject=principal.subject,
            rationale=body["rationale"],
            metadata=body["metadata"],
        )
        request.app.state.audit.record(
            principal,
            action="operations.drill.recorded",
            resource_type="operational_action",
            resource_id=action["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=body["rationale"],
            correlation_id=_correlation_id(request),
            metadata={
                "actionId": action["id"],
                "kind": body["kind"],
                "status": body["status"],
            },
        )
        return action

    @app.post("/api/v1/auth/oidc/token")
    def exchange_oidc_authorization_code(
        request: Request,
        response: Response,
        payload: Any = Body(...),
    ) -> dict[str, Any]:
        body = _validate_payload(
            payload,
            allowed={"code", "codeVerifier", "redirectUri"},
            required={"code", "codeVerifier", "redirectUri"},
        )
        errors: list[dict[str, str]] = []
        code = body.get("code")
        if not isinstance(code, str) or not code.strip() or len(code) > 4096:
            errors.append({"path": "code", "message": "code is required"})
        code_verifier = body.get("codeVerifier")
        if (
            not isinstance(code_verifier, str)
            or len(code_verifier) < 43
            or len(code_verifier) > 256
        ):
            errors.append(
                {
                    "path": "codeVerifier",
                    "message": "codeVerifier must be a valid PKCE verifier",
                }
            )
        redirect_uri = body.get("redirectUri")
        parsed_redirect = (
            urlparse(redirect_uri) if isinstance(redirect_uri, str) else None
        )
        if (
            not isinstance(redirect_uri, str)
            or not redirect_uri
            or len(redirect_uri) > 2048
            or parsed_redirect is None
            or parsed_redirect.scheme not in ("http", "https")
            or not parsed_redirect.hostname
            or any(char.isspace() for char in redirect_uri)
        ):
            errors.append(
                {
                    "path": "redirectUri",
                    "message": "redirectUri must be an http(s) URL",
                }
            )
        if errors:
            raise ValidationError(
                "invalid OIDC token exchange request", details=errors
            )
        current: Settings = request.app.state.settings
        token_url = f"{current.oidc_issuer.rstrip('/')}/token"
        try:
            with httpx.Client(
                transport=request.app.state.oidc_token_transport,
                timeout=5.0,
            ) as client:
                idp_response = client.post(
                    token_url,
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": redirect_uri,
                        "client_id": current.oidc_client_id,
                        "code_verifier": code_verifier,
                    },
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "identity provider unavailable", code="auth_unavailable"
            ) from exc
        if idp_response.status_code >= 500:
            raise ServiceUnavailableError(
                "identity provider unavailable", code="auth_unavailable"
            )
        if idp_response.status_code >= 400:
            raise AuthError(
                401,
                "OIDC authorization code exchange failed",
                "oidc_token_exchange_failed",
            )
        try:
            token_payload = idp_response.json()
        except ValueError as exc:
            raise AuthError(
                401,
                "OIDC authorization code exchange failed",
                "oidc_token_exchange_failed",
            ) from exc
        if not isinstance(token_payload, Mapping):
            raise AuthError(
                401,
                "OIDC authorization code exchange failed",
                "oidc_token_exchange_failed",
            )
        access_token = token_payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise AuthError(
                401,
                "OIDC authorization code exchange failed",
                "oidc_token_exchange_failed",
            )
        raw_expiry = token_payload.get("expires_in", 300)
        try:
            expires_in = int(raw_expiry)
        except (TypeError, ValueError):
            expires_in = 300
        if expires_in < 1:
            expires_in = 300
        token_response: dict[str, Any] = {
            "access_token": access_token,
            "token_type": (
                str(token_payload.get("token_type"))
                if isinstance(token_payload.get("token_type"), str)
                and token_payload.get("token_type")
                else "Bearer"
            ),
            "expires_in": expires_in,
        }
        scope = token_payload.get("scope")
        if isinstance(scope, str):
            token_response["scope"] = scope
        response.headers["Cache-Control"] = "no-store"
        return token_response

    @app.get("/api/v1/me/permissions")
    def me_permissions(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        registry: ProfileRegistry = request.app.state.profile_registry
        profiles = authz.profiles_for(principal)
        return {
            "principal": {
                "subject": principal.subject,
                "kind": principal.kind,
                "display_name": principal.display_name,
                "groups": sorted(principal.groups),
                "audiences": sorted(principal.audiences),
            },
            "profile_registry_version": registry.version,
            "profiles": [profile.as_dict() for profile in profiles],
            "permissions": sorted(authz.permissions_for(principal)),
        }

    @app.get("/api/v1/access/check")
    def access_check(
        request: Request,
        permission: str = Query(..., min_length=1),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        return authz.decision(principal, permission).as_dict()

    @app.get("/api/v1/audit/events")
    def list_audit_events(
        request: Request,
        limit: int = Query(default=50, ge=1, le=200),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "audit.read")
        return {"events": request.app.state.audit_store.list_recent(limit=limit)}

    # ------------------------------------------------------------------
    # Projects and workspaces
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Deployment targets and cross-workspace links (Stage 7)
    # ------------------------------------------------------------------
    @app.get("/api/v1/deployment-targets")
    def list_deployment_targets(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        return repo.list_deployment_targets()

    @app.get("/api/v1/deployment-targets/{targetId}")
    def get_deployment_target(
        targetId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        target = repo.get_deployment_target(targetId)
        if target is None:
            raise NotFoundError(f"deployment target {targetId!r} not found")
        return target

    @app.post("/api/v1/deployment-targets", status_code=201)
    def create_deployment_target(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "profile.manage")
        body = _validate_target_payload(payload)
        repo = _require_repository(request)
        target = repo.create_deployment_target(body)
        request.app.state.audit.record(
            principal,
            action="deployment_target.created",
            resource_type="deployment_target",
            resource_id=target["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=f"register deployment target {target['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "name": target["name"],
                "kind": target["kind"],
                "region": target["region"],
                "capabilities": target["capabilities"],
                "healthStatus": target["healthStatus"],
            },
        )
        return target

    @app.put("/api/v1/deployment-targets/{targetId}")
    def update_deployment_target(
        targetId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "profile.manage")
        repo = _require_repository(request)
        if repo.get_deployment_target(targetId) is None:
            raise NotFoundError(f"deployment target {targetId!r} not found")
        body = _validate_target_payload(payload, partial=True)
        target = repo.update_deployment_target(targetId, body)
        request.app.state.audit.record(
            principal,
            action="deployment_target.updated",
            resource_type="deployment_target",
            resource_id=targetId,
            outcome="success",
            profiles=decision.profiles,
            rationale=f"update deployment target {target['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "name": target["name"],
                "kind": target["kind"],
                "region": target["region"],
                "capabilities": target["capabilities"],
                "healthStatus": target["healthStatus"],
            },
        )
        return target

    @app.delete("/api/v1/deployment-targets/{targetId}", status_code=204)
    def delete_deployment_target(
        targetId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> Response:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "profile.manage")
        repo = _require_repository(request)
        repo.delete_deployment_target(targetId)
        request.app.state.audit.record(
            principal,
            action="deployment_target.deleted",
            resource_type="deployment_target",
            resource_id=targetId,
            outcome="success",
            profiles=decision.profiles,
            rationale="delete deployment target",
            correlation_id=_correlation_id(request),
            metadata={"targetId": targetId},
        )
        return Response(status_code=204)

    @app.post("/api/v1/deployment-targets/{targetId}/smoke")
    def smoke_deployment_target(
        targetId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "deployment.apply")
        repo = _require_repository(request)
        target = repo.get_deployment_target(targetId)
        if target is None:
            raise NotFoundError(f"deployment target {targetId!r} not found")
        validator = request.app.state.target_validator
        result = validator.check(target)
        health_status = "healthy" if result.get("healthy") else "unhealthy"
        updated = repo.update_deployment_target(
            targetId,
            {
                "healthStatus": health_status,
                "healthCheckedAt": utc_now(),
            },
        )
        request.app.state.audit.record(
            principal,
            action=(
                "deployment_target.smoke_passed"
                if result.get("healthy")
                else "deployment_target.smoke_failed"
            ),
            resource_type="deployment_target",
            resource_id=targetId,
            outcome="success" if result.get("healthy") else "failed",
            profiles=decision.profiles,
            rationale="deployment target smoke validation",
            correlation_id=_correlation_id(request),
            metadata={
                "targetId": targetId,
                "kind": target["kind"],
                "healthStatus": health_status,
                "details": result.get("details", {}),
            },
        )
        return updated

    @app.put("/api/v1/workspaces/{workspaceId}/target")
    def update_workspace_target(
        workspaceId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "deployment.apply")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        body = _validate_payload(
            payload, allowed={"deploymentTargetId"}, required={"deploymentTargetId"}
        )
        target_id = body.get("deploymentTargetId")
        if target_id is not None:
            if not isinstance(target_id, str) or not target_id.strip():
                raise ValidationError(
                    "deploymentTargetId must be a string or null",
                    details=[
                        {
                            "path": "deploymentTargetId",
                            "message": "deploymentTargetId must be a string or null",
                        }
                    ],
                )
            if repo.get_deployment_target(target_id) is None:
                raise ValidationError(
                    "deployment target not found",
                    details=[
                        {
                            "path": "deploymentTargetId",
                            "message": f"deployment target {target_id!r} not found",
                        }
                    ],
                )
        previous = workspace.get("deploymentTargetId")
        updated = repo.update_workspace_target(workspaceId, target_id)
        request.app.state.audit.record(
            principal,
            action="workspace.target.changed",
            resource_type="workspace",
            resource_id=workspaceId,
            outcome="success",
            profiles=decision.profiles,
            rationale="pin workspace deployment target",
            correlation_id=_correlation_id(request),
            metadata={
                "workspaceId": workspaceId,
                "previousTargetId": previous,
                "deploymentTargetId": target_id,
            },
        )
        return updated

    def _link_asset_bundle(
        repo: ControlPlaneRepository,
        authz: Authorizer,
        principal: Principal,
        asset_id: str,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        asset = repo.get_asset(asset_id)
        if asset is None or not _asset_visible(authz, principal, asset):
            raise NotFoundError(f"asset {asset_id!r} not found")
        workspace = repo.get_workspace(asset["workspaceId"])
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if (
            workspace is None
            or project is None
            or not _project_accessible(authz, principal, project)
        ):
            raise NotFoundError(f"asset {asset_id!r} not found")
        return asset, workspace, project

    @app.post("/api/v1/cross-workspace-links", status_code=201)
    def request_cross_workspace_link(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        body = _validate_cross_workspace_link_payload(payload)
        asset, workspace, _project = _link_asset_bundle(
            repo, authz, principal, body["assetId"]
        )
        target, target_workspace, _target_project = _link_asset_bundle(
            repo, authz, principal, body["targetAssetId"]
        )
        if workspace["id"] == target_workspace["id"]:
            raise ValidationError(
                "cross-workspace link request must reference assets in different workspaces",
                details=[
                    {
                        "path": "targetAssetId",
                        "message": "assets must be in different workspaces",
                    }
                ],
            )
        minimum_rank = max(
            CLASSIFICATION_RANK.get(str(asset.get("classification")), 0),
            CLASSIFICATION_RANK.get(str(target.get("classification")), 0),
        )
        if CLASSIFICATION_RANK[body["dataClassification"]] < minimum_rank:
            raise ValidationError(
                "cross-workspace link classification is insufficient",
                details=[
                    {
                        "path": "dataClassification",
                        "message": "dataClassification must cover both endpoint assets",
                    }
                ],
            )
        link_request = repo.create_cross_workspace_link_request(
            {**body, "requestedBy": principal.subject}
        )
        request.app.state.audit.record(
            principal,
            action="cross_workspace_link.requested",
            resource_type="cross_workspace_link",
            resource_id=link_request["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=body["rationale"],
            correlation_id=_correlation_id(request),
            metadata={
                "assetId": body["assetId"],
                "targetAssetId": body["targetAssetId"],
                "role": body["role"],
                "dataClassification": body["dataClassification"],
                "protocol": body.get("protocol"),
            },
        )
        return link_request

    @app.get("/api/v1/cross-workspace-links")
    def list_cross_workspace_links(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        visible: list[dict[str, Any]] = []
        for item in repo.list_cross_workspace_link_requests():
            try:
                _link_asset_bundle(repo, authz, principal, item["assetId"])
                _link_asset_bundle(repo, authz, principal, item["targetAssetId"])
            except NotFoundError:
                continue
            visible.append(item)
        return visible

    def _decide_cross_workspace_link(
        request: Request,
        requestId: str,
        payload: Any,
        principal: Principal,
        decision_value: str,
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "deployment.approve")
        body = _validate_payload(
            payload, allowed={"rationale"}, required={"rationale"}
        )
        rationale = body.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValidationError(
                "rationale is required",
                details=[{"path": "rationale", "message": "rationale is required"}],
            )
        repo = _require_repository(request)
        link_request = repo.get_cross_workspace_link_request(requestId)
        if link_request is None:
            raise NotFoundError(
                f"cross-workspace link request {requestId!r} not found"
            )
        if link_request["status"] != "pending":
            raise ConflictError("cross-workspace link request is already decided")
        if link_request["requestedBy"] == principal.subject:
            raise DomainError(
                409,
                "separation_of_duties_violation",
                "approver must differ from the cross-workspace link requester",
            )
        _link_asset_bundle(repo, authz, principal, link_request["assetId"])
        _link_asset_bundle(repo, authz, principal, link_request["targetAssetId"])
        updated = repo.decide_cross_workspace_link_request(
            requestId,
            status=decision_value,
            approved_by=principal.subject,
        )
        request.app.state.audit.record(
            principal,
            action=(
                "cross_workspace_link.approved"
                if decision_value == "approved"
                else "cross_workspace_link.rejected"
            ),
            resource_type="cross_workspace_link",
            resource_id=requestId,
            outcome="success",
            profiles=decision.profiles,
            rationale=rationale.strip(),
            correlation_id=_correlation_id(request),
            metadata={
                "assetId": link_request["assetId"],
                "targetAssetId": link_request["targetAssetId"],
                "role": link_request["role"],
                "dataClassification": link_request["dataClassification"],
                "status": decision_value,
            },
        )
        return updated

    @app.post("/api/v1/cross-workspace-links/{requestId}/approve")
    def approve_cross_workspace_link(
        requestId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        return _decide_cross_workspace_link(
            request, requestId, payload, principal, "approved"
        )

    @app.post("/api/v1/cross-workspace-links/{requestId}/reject")
    def reject_cross_workspace_link(
        requestId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        return _decide_cross_workspace_link(
            request, requestId, payload, principal, "rejected"
        )

    @app.get("/api/v1/projects")
    def list_projects(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        return [
            project
            for project in repo.list_projects()
            if _project_accessible(authz, principal, project)
        ]

    @app.get("/api/v1/projects/{projectId}")
    def get_project(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        return project

    @app.put("/api/v1/projects/{projectId}")
    def update_project(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        registry: ProfileRegistry = request.app.state.profile_registry
        repo = _require_repository(request)
        current = repo.get_project(projectId)
        if current is None or not _project_accessible(authz, principal, current):
            raise NotFoundError(f"project {projectId!r} not found")
        body = _validate_project_payload(payload, registry)
        body.setdefault("description", current.get("description", ""))
        project = repo.update_project(projectId, body)
        request.app.state.audit.record(
            principal,
            action="project.updated",
            resource_type="project",
            resource_id=projectId,
            outcome="success",
            profiles=decision.profiles,
            rationale=f"update project {project['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "name": project["name"],
                "owner": project["owner"],
                "projectProfile": project["projectProfile"],
                "previousProjectProfile": current.get("projectProfile"),
                "version": project["version"],
            },
        )
        return project

    def _accessible_project(
        request: Request, principal: Principal, project_id: str
    ) -> tuple[Authorizer, Authorizer.__class__ if False else Any, dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        repo = _require_repository(request)
        project = repo.get_project(project_id)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {project_id!r} not found")
        return authz, repo, project

    @app.put("/api/v1/projects/{projectId}/repository")
    def bind_project_repository(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        body = _validate_repository_payload(payload)
        service: GitProposalService | None = request.app.state.git_proposal_service
        if service is None:
            raise ServiceUnavailableError(
                "git proposal service is not configured",
                code="git_sync_unavailable",
            )
        return service.bind_repository(
            principal, projectId, body, correlation_id=_correlation_id(request)
        )

    @app.post("/api/v1/projects/{projectId}/proposals", status_code=201)
    def create_project_proposal(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.write")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        body = _validate_proposal_payload(payload)
        service: GitProposalService | None = request.app.state.git_proposal_service
        if service is None:
            raise ServiceUnavailableError(
                "git proposal service is not configured",
                code="git_sync_unavailable",
            )
        return service.create_proposal(
            principal, projectId, body, correlation_id=_correlation_id(request)
        )

    @app.get("/api/v1/projects/{projectId}/proposals")
    def list_project_proposals(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        service: GitProposalService | None = request.app.state.git_proposal_service
        if service is None:
            raise ServiceUnavailableError(
                "git proposal service is not configured",
                code="git_sync_unavailable",
            )
        return service.list_proposals(projectId)

    @app.get("/api/v1/projects/{projectId}/proposals/{proposalId}")
    def get_project_proposal(
        projectId: str,
        proposalId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        service: GitProposalService | None = request.app.state.git_proposal_service
        if service is None:
            raise ServiceUnavailableError(
                "git proposal service is not configured",
                code="git_sync_unavailable",
            )
        return service.get_proposal(
            principal, projectId, proposalId, correlation_id=_correlation_id(request)
        )

    @app.post("/api/v1/projects/{projectId}/versions", status_code=201)
    def create_project_version(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.write")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        body = _validate_version_payload(payload)
        service: PromotionService | None = request.app.state.promotion_service
        if service is None:
            raise ServiceUnavailableError(
                "promotion service is not configured",
                code="promotion_unavailable",
            )
        return service.create_version(
            principal, projectId, body, correlation_id=_correlation_id(request)
        )

    @app.get("/api/v1/projects/{projectId}/versions")
    def list_project_versions(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        service: PromotionService | None = request.app.state.promotion_service
        if service is None:
            raise ServiceUnavailableError(
                "promotion service is not configured",
                code="promotion_unavailable",
            )
        return service.list_versions(projectId)

    @app.post("/api/v1/projects/{projectId}/promotions", status_code=201)
    def request_project_promotion(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.write")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        body = _validate_promotion_payload(payload)
        service: PromotionService | None = request.app.state.promotion_service
        if service is None:
            raise ServiceUnavailableError(
                "promotion service is not configured",
                code="promotion_unavailable",
            )
        return service.create_promotion(
            principal, projectId, body, correlation_id=_correlation_id(request)
        )

    @app.get("/api/v1/projects/{projectId}/promotions")
    def list_project_promotions(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        service: PromotionService | None = request.app.state.promotion_service
        if service is None:
            raise ServiceUnavailableError(
                "promotion service is not configured",
                code="promotion_unavailable",
            )
        return service.list_promotions(projectId)

    @app.post("/api/v1/projects/{projectId}/promotions/{promotionId}/approve")
    def approve_project_promotion(
        projectId: str,
        promotionId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        body = _validate_rationale_payload(payload)
        service: PromotionService | None = request.app.state.promotion_service
        if service is None:
            raise ServiceUnavailableError(
                "promotion service is not configured",
                code="promotion_unavailable",
            )
        return service.approve_promotion(
            principal,
            projectId,
            promotionId,
            body["rationale"],
            correlation_id=_correlation_id(request),
        )

    @app.post("/api/v1/projects/{projectId}/promotions/{promotionId}/reject")
    def reject_project_promotion(
        projectId: str,
        promotionId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        _accessz, _repo, _project = _accessible_project(request, principal, projectId)
        body = _validate_rationale_payload(payload)
        service: PromotionService | None = request.app.state.promotion_service
        if service is None:
            raise ServiceUnavailableError(
                "promotion service is not configured",
                code="promotion_unavailable",
            )
        return service.reject_promotion(
            principal,
            projectId,
            promotionId,
            body["rationale"],
            correlation_id=_correlation_id(request),
        )

    @app.post("/api/v1/projects", status_code=201)
    def create_project(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        registry: ProfileRegistry = request.app.state.profile_registry
        repo = _require_repository(request)
        correlation = _correlation_id(request)
        try:
            body = _validate_project_payload(payload, registry)
        except ValidationError as exc:
            request.app.state.audit.record(
                principal,
                action="project.rejected",
                resource_type="project",
                resource_id="-",
                outcome="failed",
                profiles=decision.profiles,
                rationale="project validation failed",
                correlation_id=correlation,
                metadata={"error": exc.detail, "details": exc.details},
            )
            raise
        project = repo.create_project(body)
        request.app.state.audit.record(
            principal,
            action="project.created",
            resource_type="project",
            resource_id=project["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=f"create project {project['name']}",
            correlation_id=correlation,
            metadata={
                "name": project["name"],
                "owner": project["owner"],
                "projectProfile": project["projectProfile"],
            },
        )
        return project

    @app.get("/api/v1/projects/{projectId}/workspaces")
    def list_workspaces(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        return repo.list_workspaces(projectId)

    @app.post("/api/v1/projects/{projectId}/workspaces", status_code=201)
    def create_workspace(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        body = _validate_workspace_payload(payload)
        target_id = body.get("deploymentTargetId")
        if target_id is not None and repo.get_deployment_target(str(target_id)) is None:
            raise ValidationError(
                "deployment target not found",
                details=[
                    {
                        "path": "deploymentTargetId",
                        "message": f"deployment target {target_id!r} not found",
                    }
                ],
            )
        workspace = repo.create_workspace(projectId, body)
        request.app.state.audit.record(
            principal,
            action="workspace.created",
            resource_type="workspace",
            resource_id=workspace["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=f"create workspace {workspace['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "projectId": projectId,
                "name": workspace["name"],
                "environment": workspace["environment"],
                "logicalIsolation": workspace["logicalIsolation"],
                "deploymentTargetId": workspace.get("deploymentTargetId"),
            },
        )
        return workspace


    @app.delete("/api/v1/projects/{projectId}", status_code=204)
    def delete_project(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ):
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        repo.delete_project(projectId)
        request.app.state.audit.record(
            principal,
            action="project.deleted",
            resource_type="project",
            resource_id=projectId,
            outcome="success",
            profiles=decision.profiles,
            rationale=f"delete project {project['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "name": project["name"],
                "owner": project["owner"],
                "projectProfile": project["projectProfile"],
            },
        )
        return Response(status_code=204)

    @app.get("/api/v1/projects/{projectId}/service-principals")
    def list_service_principals(
        projectId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        return repo.list_service_principals(projectId)

    @app.post(
        "/api/v1/projects/{projectId}/service-principals",
        status_code=201,
    )
    def create_service_principal(
        projectId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        project = repo.get_project(projectId)
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"project {projectId!r} not found")
        registry: ProfileRegistry = request.app.state.profile_registry
        body = _validate_service_principal_payload(payload, registry)
        service_principal = repo.create_service_principal(projectId, body)
        request.app.state.audit.record(
            principal,
            action="service_principal.registered",
            resource_type="service_principal",
            resource_id=service_principal["name"],
            outcome="success",
            profiles=decision.profiles,
            rationale=f"register service principal {service_principal['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "projectId": projectId,
                "purpose": service_principal["purpose"],
                "projectProfile": service_principal["projectProfile"],
            },
        )
        return service_principal

    # ------------------------------------------------------------------
    # Governed source connections
    # ------------------------------------------------------------------
    @app.get("/api/v1/workspaces/{workspaceId}/source-connections")
    def list_source_connections(
        workspaceId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        return repo.list_source_connections(workspaceId)

    @app.post(
        "/api/v1/workspaces/{workspaceId}/source-connections",
        status_code=201,
    )
    def create_source_connection(
        workspaceId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        body = _validate_source_connection_payload(payload)
        connection = repo.create_source_connection(workspaceId, body)
        request.app.state.audit.record(
            principal,
            action="source_connection.created",
            resource_type="source_connection",
            resource_id=connection["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=f"register source connection {connection['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "workspaceId": workspaceId,
                "engine": connection["engine"],
                "host": connection["host"],
                "database": connection["database"],
                "schema": connection["schema"],
                "secretRef": connection["secretRef"],
            },
        )
        return connection

    def _accessible_source_connection(
        request: Request, principal: Principal, connection_id: str
    ) -> tuple[Any, Any, Authorizer, dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        repo = _require_repository(request)
        connection = repo.get_source_connection(connection_id)
        if connection is None:
            raise NotFoundError(f"source connection {connection_id!r} not found")
        workspace = repo.get_workspace(connection["workspaceId"])
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"source connection {connection_id!r} not found")
        return repo, connection, authz, connection

    @app.post("/api/v1/source-connections/{connectionId}/validate")
    def validate_source_connection(
        connectionId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo, connection, _authz, _ = _accessible_source_connection(
            request, principal, connectionId
        )
        service: SourceConnectionService | None = getattr(
            request.app.state, "source_connection_service", None
        )
        if service is None:
            raise ServiceUnavailableError(
                "source connection validation is not configured",
                code="source_probe_unavailable",
            )
        try:
            validated = service.validate(connectionId)
        except DomainError as exc:
            request.app.state.audit.record(
                principal,
                action="source_connection.validation_failed",
                resource_type="source_connection",
                resource_id=connectionId,
                outcome="failed",
                profiles=decision.profiles,
                rationale="source connection validation failed",
                correlation_id=_correlation_id(request),
                metadata={"status": "failed", "error": exc.code},
            )
            raise
        request.app.state.audit.record(
            principal,
            action="source_connection.validated",
            resource_type="source_connection",
            resource_id=connectionId,
            outcome="success",
            profiles=decision.profiles,
            rationale=f"validated source connection {connection['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "workspaceId": connection["workspaceId"],
                "engine": connection["engine"],
                "status": validated["status"],
            },
        )
        return validated

    @app.post("/api/v1/source-connections/{connectionId}/discover")
    def discover_source_connection_tables(
        connectionId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo, connection, _authz, _ = _accessible_source_connection(
            request, principal, connectionId
        )
        service: SourceConnectionService | None = getattr(
            request.app.state, "source_connection_service", None
        )
        if service is None:
            raise ServiceUnavailableError(
                "source table discovery is not configured",
                code="source_probe_unavailable",
            )
        try:
            discovered = service.discover_tables(connectionId)
        except DomainError as exc:
            request.app.state.audit.record(
                principal,
                action="source_connection.discovery_failed",
                resource_type="source_connection",
                resource_id=connectionId,
                outcome="failed",
                profiles=decision.profiles,
                rationale="source table discovery failed",
                correlation_id=_correlation_id(request),
                metadata={"error": exc.code},
            )
            raise
        request.app.state.audit.record(
            principal,
            action="source_connection.tables_discovered",
            resource_type="source_connection",
            resource_id=connectionId,
            outcome="success",
            profiles=decision.profiles,
            rationale=f"discovered source tables for {connection['name']}",
            correlation_id=_correlation_id(request),
            metadata={
                "workspaceId": connection["workspaceId"],
                "schema": connection["schema"],
                "tableCount": len(discovered["discoveredTables"]),
            },
        )
        return discovered

    # ------------------------------------------------------------------
    # Assets
    # ------------------------------------------------------------------
    @app.get("/api/v1/workspaces/{workspaceId}/assets")
    def list_assets(
        workspaceId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        return [
            asset
            for asset in repo.list_assets(workspaceId)
            if _asset_visible(authz, principal, asset)
        ]

    @app.post("/api/v1/workspaces/{workspaceId}/assets", status_code=201)
    def create_asset(
        workspaceId: str,
        request: Request,
        response: Response,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        correlation = _correlation_id(request)
        validator: ContractValidator = request.app.state.contract_validator
        registry: ProfileRegistry = request.app.state.profile_registry
        try:
            if not isinstance(payload, Mapping):
                raise ValidationError("asset payload must be a JSON object")
            if payload.get("workspaceId") != workspaceId:
                raise ValidationError(
                    "asset workspaceId does not match the target workspace",
                    details=[
                        {
                            "path": "workspaceId",
                            "message": "asset workspaceId must equal path workspaceId",
                        }
                    ],
                )
            validator.validate_asset(payload)
            if payload.get("projectProfile") not in registry.profiles:
                raise ContractValidationError(
                    [
                        {
                            "path": "projectProfile",
                            "message": "projectProfile must be a known project profile",
                        }
                    ]
                )
        except ContractValidationError as exc:
            request.app.state.audit.record(
                principal,
                action="asset.rejected",
                resource_type="asset",
                resource_id=str(
                    payload.get("id", "-") if isinstance(payload, Mapping) else "-"
                ),
                outcome="failed",
                profiles=decision.profiles,
                rationale="asset contract validation failed",
                correlation_id=correlation,
                metadata={"details": exc.details},
            )
            raise
        asset = repo.create_asset(workspaceId, payload)
        response.headers["ETag"] = f'"{asset["version"]}"'
        request.app.state.audit.record(
            principal,
            action="asset.created",
            resource_type="asset",
            resource_id=asset["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=f"create asset {asset['id']}",
            correlation_id=correlation,
            metadata={
                "workspaceId": workspaceId,
                "projectId": asset.get("projectId"),
                "kind": asset["kind"],
                "classification": asset["classification"],
                "schemaVersion": asset["schemaVersion"],
                "version": asset["version"],
            },
        )
        return asset

    @app.get("/api/v1/assets/{assetId}")
    def get_asset(
        assetId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        asset = repo.get_asset(assetId)
        if asset is None or not _asset_visible(authz, principal, asset):
            raise NotFoundError(f"asset {assetId!r} not found")
        workspace = repo.get_workspace(asset["workspaceId"])
        project = (
            repo.get_project(workspace["projectId"]) if workspace else None
        )
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"asset {assetId!r} not found")
        return asset

    @app.put("/api/v1/assets/{assetId}")
    def update_asset(
        assetId: str,
        request: Request,
        response: Response,
        payload: Any = Body(...),
        if_match: str | None = Header(default=None, alias="If-Match"),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        correlation = _correlation_id(request)
        if if_match is None or not if_match.strip():
            raise PreconditionRequiredError()
        raw_version = if_match.strip()
        if raw_version.startswith("W/"):
            raw_version = raw_version[2:]
        raw_version = raw_version.strip().strip('"')
        if not raw_version.isdigit() or int(raw_version) < 1:
            raise ValidationError(
                "If-Match must contain a positive integer version",
                details=[{"path": "If-Match", "message": "invalid version"}],
            )
        expected_version = int(raw_version)
        current = repo.get_asset(assetId)
        if current is None:
            raise NotFoundError(f"asset {assetId!r} not found")
        workspace = repo.get_workspace(current["workspaceId"])
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"asset {assetId!r} not found")
        validator: ContractValidator = request.app.state.contract_validator
        registry: ProfileRegistry = request.app.state.profile_registry
        try:
            if not isinstance(payload, Mapping):
                raise ValidationError("asset payload must be a JSON object")
            if payload.get("id") != assetId:
                raise ValidationError("asset id cannot be changed")
            if payload.get("workspaceId") != current["workspaceId"]:
                raise ValidationError("asset workspaceId cannot be changed")
            validator.validate_asset(payload)
            if payload.get("projectProfile") not in registry.profiles:
                raise ContractValidationError(
                    [
                        {
                            "path": "projectProfile",
                            "message": "projectProfile must be a known project profile",
                        }
                    ]
                )
        except ContractValidationError as exc:
            request.app.state.audit.record(
                principal,
                action="asset.rejected",
                resource_type="asset",
                resource_id=assetId,
                outcome="failed",
                profiles=decision.profiles,
                rationale="asset contract validation failed",
                correlation_id=correlation,
                metadata={"details": exc.details},
            )
            raise
        try:
            asset = repo.update_asset(
                assetId, payload, expected_version=expected_version
            )
        except ConflictError as exc:
            request.app.state.audit.record(
                principal,
                action="asset.update_conflict",
                resource_type="asset",
                resource_id=assetId,
                outcome="denied",
                profiles=decision.profiles,
                rationale="optimistic concurrency conflict",
                correlation_id=correlation,
                metadata={"expectedVersion": expected_version, "details": exc.details},
            )
            raise
        response.headers["ETag"] = f'"{asset["version"]}"'
        request.app.state.audit.record(
            principal,
            action="asset.updated",
            resource_type="asset",
            resource_id=assetId,
            outcome="success",
            profiles=decision.profiles,
            rationale=f"update asset {assetId}",
            correlation_id=correlation,
            metadata={
                "workspaceId": asset["workspaceId"],
                "expectedVersion": expected_version,
                "version": asset["version"],
            },
        )
        return asset

    # ------------------------------------------------------------------
    # Governed pipeline ingestion runs
    # ------------------------------------------------------------------
    @app.get(
        "/api/v1/workspaces/{workspaceId}/assets/{assetId}/ingestion-runs"
    )
    def list_ingestion_runs(
        workspaceId: str,
        assetId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        asset = repo.get_asset(assetId)
        if asset is None or asset.get("workspaceId") != workspaceId:
            raise NotFoundError(f"asset {assetId!r} not found")
        workspace = repo.get_workspace(workspaceId)
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"asset {assetId!r} not found")
        return _reconcile_run_history(
            request, repo.list_ingestion_runs(workspaceId, assetId), "ingestion"
        )

    @app.post(
        "/api/v1/workspaces/{workspaceId}/assets/{assetId}/ingestion-runs",
        status_code=201,
    )
    def trigger_ingestion_run(
        workspaceId: str,
        assetId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        asset = repo.get_asset(assetId)
        if asset is None or asset.get("workspaceId") != workspaceId:
            raise NotFoundError(f"asset {assetId!r} not found")
        workspace = repo.get_workspace(workspaceId)
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"asset {assetId!r} not found")
        body = _validate_ingestion_payload(payload)
        if asset.get("kind") != "pipeline":
            raise ValidationError(
                "ingestion runs require a pipeline asset",
                details=[
                    {
                        "path": "assetId",
                        "message": "asset kind must be pipeline",
                    }
                ],
            )
        config = asset.get("configuration") or {}
        job = config.get("job")
        if not isinstance(job, str) or not job.strip():
            raise ValidationError(
                "pipeline asset has no configured job",
                details=[{"path": "configuration.job", "message": "job is required"}],
            )
        runner = getattr(request.app.state, "ingestion_runner", None)
        if runner is None:
            raise ServiceUnavailableError(
                "pipeline ingestion runner is not configured",
                code="ingestion_unavailable",
            )
        rationale = body.get("rationale") or ""
        run = repo.create_ingestion_run(
            workspaceId,
            {
                "assetId": assetId,
                "job": job.strip(),
                "status": "triggered",
                "rationale": rationale,
                "triggeredBy": principal.subject,
            },
        )
        correlation = _correlation_id(request)
        try:
            dagster_run_id = runner.trigger(job.strip())
        except DomainError as exc:
            safe_code = exc.code if isinstance(exc, DomainError) else "ingestion_trigger_failed"
            failed = repo.update_ingestion_run(
                run["id"],
                status="failed",
                error="pipeline trigger failed",
            )
            request.app.state.audit.record(
                principal,
                action="ingestion.run_failed",
                resource_type="ingestion_run",
                resource_id=failed["id"],
                outcome="failed",
                profiles=decision.profiles,
                rationale="pipeline ingestion trigger failed",
                correlation_id=correlation,
                metadata={
                    "workspaceId": workspaceId,
                    "assetId": assetId,
                    "job": run["job"],
                    "errorCode": safe_code,
                },
            )
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed with redacted detail
            failed = repo.update_ingestion_run(
                run["id"],
                status="failed",
                error="pipeline trigger failed",
            )
            request.app.state.audit.record(
                principal,
                action="ingestion.run_failed",
                resource_type="ingestion_run",
                resource_id=failed["id"],
                outcome="failed",
                profiles=decision.profiles,
                rationale="pipeline ingestion trigger failed",
                correlation_id=correlation,
                metadata={
                    "workspaceId": workspaceId,
                    "assetId": assetId,
                    "job": run["job"],
                    "errorCode": "ingestion_trigger_failed",
                },
            )
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline trigger failed",
            ) from exc
        run = repo.update_ingestion_run(run["id"], dagsterRunId=dagster_run_id)
        request.app.state.audit.record(
            principal,
            action="ingestion.run_triggered",
            resource_type="ingestion_run",
            resource_id=run["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=rationale or f"trigger pipeline {assetId}",
            correlation_id=correlation,
            metadata={
                "workspaceId": workspaceId,
                "assetId": assetId,
                "job": run["job"],
                "dagsterRunId": dagster_run_id,
            },
        )
        return run

    # ------------------------------------------------------------------
    # Governed Silver/Gold transformation runs
    # ------------------------------------------------------------------
    @app.get("/api/v1/workspaces/{workspaceId}/transformations")
    def list_transformation_runs(
        workspaceId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.read")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        return _reconcile_run_history(
            request, repo.list_transformation_runs(workspaceId), "transformation"
        )

    @app.post("/api/v1/workspaces/{workspaceId}/transformations", status_code=201)
    def trigger_transformation_run(
        workspaceId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        body = _validate_transformation_payload(payload)
        target = body["target"]
        job = TRANSFORMATION_JOBS[target]
        runner = getattr(request.app.state, "ingestion_runner", None)
        if runner is None:
            raise ServiceUnavailableError(
                "transformation runner is not configured",
                code="ingestion_unavailable",
            )
        rationale = body.get("rationale") or ""
        run = repo.create_transformation_run(
            workspaceId,
            {
                "target": target,
                "job": job,
                "status": "triggered",
                "rationale": rationale,
                "triggeredBy": principal.subject,
            },
        )
        correlation = _correlation_id(request)
        try:
            dagster_run_id = runner.trigger(job)
        except DomainError as exc:
            failed = repo.update_transformation_run(
                run["id"],
                status="failed",
                error="transformation trigger failed",
            )
            request.app.state.audit.record(
                principal,
                action="transformation.run_failed",
                resource_type="transformation_run",
                resource_id=failed["id"],
                outcome="failed",
                profiles=decision.profiles,
                rationale="transformation trigger failed",
                correlation_id=correlation,
                metadata={
                    "workspaceId": workspaceId,
                    "target": target,
                    "job": job,
                    "errorCode": exc.code,
                },
            )
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed with redacted detail
            failed = repo.update_transformation_run(
                run["id"],
                status="failed",
                error="transformation trigger failed",
            )
            request.app.state.audit.record(
                principal,
                action="transformation.run_failed",
                resource_type="transformation_run",
                resource_id=failed["id"],
                outcome="failed",
                profiles=decision.profiles,
                rationale="transformation trigger failed",
                correlation_id=correlation,
                metadata={
                    "workspaceId": workspaceId,
                    "target": target,
                    "job": job,
                    "errorCode": "transformation_trigger_failed",
                },
            )
            raise DomainError(
                502,
                "transformation_trigger_failed",
                "transformation trigger failed",
            ) from exc
        run = repo.update_transformation_run(
            run["id"], dagsterRunId=dagster_run_id
        )
        request.app.state.audit.record(
            principal,
            action="transformation.run_triggered",
            resource_type="transformation_run",
            resource_id=run["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=rationale or f"trigger {target} transformation",
            correlation_id=correlation,
            metadata={
                "workspaceId": workspaceId,
                "target": target,
                "job": job,
                "dagsterRunId": dagster_run_id,
            },
        )
        return run

    # ------------------------------------------------------------------
    # Governed report definition validation and query preview
    # ------------------------------------------------------------------
    @app.post("/api/v1/workspaces/{workspaceId}/reports/validate")
    def validate_report_definition(
        workspaceId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        decision = authz.require(principal, "asset.write")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        body = _validate_report_validation_payload(payload)
        asset = {
            "id": str(body.get("id") or "report-preview"),
            "name": str(body.get("name") or "Report preview"),
            "configuration": dict(body["configuration"]),
            "contract": str(body.get("contract") or "CONTRACT-REPORT-PREVIEW"),
            "owner": str(body.get("owner") or "preview"),
            "classification": str(body.get("classification") or "internal"),
            "schemaVersion": str(body.get("schemaVersion") or "1.0.0"),
            "projectProfile": str(body.get("projectProfile") or "viewer"),
            "servicePrincipal": str(
                body.get("servicePrincipal") or "preview-runtime"
            ),
        }
        correlation = _correlation_id(request)
        try:
            preview = report_definition_preview(asset)
        except ValidationError as exc:
            request.app.state.audit.record(
                principal,
                action="report.definition_invalid",
                resource_type="report_definition",
                resource_id=asset["id"],
                outcome="failed",
                profiles=decision.profiles,
                rationale="report definition validation failed",
                correlation_id=correlation,
                metadata={
                    "workspaceId": workspaceId,
                    "details": exc.details,
                },
            )
            raise
        request.app.state.audit.record(
            principal,
            action="report.definition_validated",
            resource_type="report_definition",
            resource_id=asset["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale="report definition validated",
            correlation_id=correlation,
            metadata={
                "workspaceId": workspaceId,
                "format": preview["format"],
                "dataset": preview["dataset"],
                "panelCount": preview["panelCount"],
            },
        )
        return preview

    # ------------------------------------------------------------------
    # Trust observations, catalog and trust cards
    # ------------------------------------------------------------------
    @app.post("/api/v1/trust/snapshots", status_code=201)
    def ingest_trust_snapshot(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        profiles = _require_any_permission(
            authz, principal, ("asset.write", "database.write")
        )
        repo = _require_repository(request)
        body = _validate_snapshot_payload(payload)
        asset = repo.get_asset(body["assetId"])
        if asset is None or not _asset_visible(authz, principal, asset):
            raise NotFoundError(f"asset {body['assetId']!r} not found")
        snapshot = repo.save_trust_snapshot(body["assetId"], body)
        request.app.state.audit.record(
            principal,
            action="trust.snapshot.recorded",
            resource_type="asset",
            resource_id=body["assetId"],
            outcome="success",
            profiles=profiles,
            rationale="record product trust observation",
            correlation_id=_correlation_id(request),
            metadata={
                "snapshotId": snapshot["id"],
                "observedAt": snapshot["observedAt"],
                "qualityStatus": snapshot["qualityStatus"],
                "healthStatus": snapshot["healthStatus"],
            },
        )
        return snapshot

    @app.get("/api/v1/catalog/assets")
    def search_catalog_assets(
        request: Request,
        q: str | None = Query(default=None, max_length=200),
        kind: str | None = Query(default=None),
        owner: str | None = Query(default=None),
        lifecycleStatus: str | None = Query(default=None),
        freshnessStatus: str | None = Query(default=None),
        healthStatus: str | None = Query(default=None),
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "catalog.read")
        repo = _require_repository(request)
        errors: list[dict[str, str]] = []
        if kind is not None and kind not in ASSET_KINDS:
            errors.append({"path": "kind", "message": "unknown asset kind"})
        if lifecycleStatus is not None and lifecycleStatus not in LIFECYCLE_STATUSES:
            errors.append(
                {"path": "lifecycleStatus", "message": "unknown lifecycle status"}
            )
        if freshnessStatus is not None and freshnessStatus not in FRESHNESS_STATUSES:
            errors.append(
                {"path": "freshnessStatus", "message": "unknown freshness status"}
            )
        if healthStatus is not None and healthStatus not in HEALTH_STATUSES:
            errors.append(
                {"path": "healthStatus", "message": "unknown health status"}
            )
        if errors:
            raise ValidationError("invalid catalog filter", details=errors)
        now = datetime.now(timezone.utc)
        cards: list[dict[str, Any]] = []
        for asset in repo.list_all_assets():
            if not _asset_visible(authz, principal, asset):
                continue
            snapshot = repo.latest_trust_snapshot(asset["id"])
            cards.append(
                build_trust_card(
                    asset,
                    project_id=str(asset.get("projectId") or ""),
                    snapshot=snapshot,
                    now=now,
                    provenance=asset.get("provenance"),
                    declared_links=asset.get("links"),
                )
            )
        filtered = filter_trust_cards(
            cards,
            q=q,
            kind=kind,
            owner=owner,
            lifecycle_status=lifecycleStatus,
            freshness_status=freshnessStatus,
            health_status=healthStatus,
        )
        return list(filtered)

    @app.get("/api/v1/catalog/assets/{assetId}")
    def get_catalog_asset(
        assetId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "catalog.read")
        repo = _require_repository(request)
        asset = repo.get_asset(assetId)
        if asset is None or not _asset_visible(authz, principal, asset):
            raise NotFoundError(f"asset {assetId!r} not found")
        snapshot = repo.latest_trust_snapshot(assetId)
        return build_trust_card(
            asset,
            project_id=str(asset.get("projectId") or ""),
            snapshot=snapshot,
            now=datetime.now(timezone.utc),
            provenance=asset.get("provenance"),
            declared_links=asset.get("links"),
        )

    # ------------------------------------------------------------------
    # Deployments and workflow tasks
    # ------------------------------------------------------------------
    @app.post("/api/v1/workspaces/{workspaceId}/deployments", status_code=202)
    def request_deployment(
        workspaceId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        repo = _require_repository(request)
        body = _validate_deployment_payload(payload)
        required_permission = (
            "deployment.plan"
            if body["action"] == "plan"
            else "deployment.apply"
        )
        decision = authz.require(principal, required_permission)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        correlation = _correlation_id(request)
        rationale = body.get("rationale")
        deployment = repo.create_deployment(
            workspaceId,
            {
                "action": body["action"],
                "status": "queued",
                "initiator": principal.subject,
                "initiatorKind": principal.kind,
                "executedAs": principal.subject,
                "executedAsKind": principal.kind,
                "targetRevision": body.get("targetRevision"),
                "rationale": rationale,
            },
        )
        repo.create_deployment_job(
            deployment["id"],
            workspaceId,
            body["action"],
            status="queued",
            max_attempts=request.app.state.settings.deployment_max_attempts,
        )
        process_instance_id: str | None = None
        request.app.state.audit.record(
            principal,
            action="deployment.requested",
            resource_type="deployment",
            resource_id=deployment["id"],
            outcome="success",
            profiles=decision.profiles,
            rationale=rationale,
            correlation_id=correlation,
            metadata={
                "workspaceId": workspaceId,
                "action": body["action"],
                "targetRevision": body.get("targetRevision"),
                "processInstanceId": process_instance_id,
            },
        )
        return deployment


    @app.get("/api/v1/workspaces/{workspaceId}/deployments")
    def list_workspace_deployments(
        workspaceId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        workspace = repo.get_workspace(workspaceId)
        if workspace is None:
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        project = repo.get_project(workspace["projectId"])
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"workspace {workspaceId!r} not found")
        return repo.list_deployments(workspaceId)

    @app.get("/api/v1/deployments/{deploymentId}")
    def get_deployment(
        deploymentId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        deployment = repo.get_deployment(deploymentId)
        if deployment is None:
            raise NotFoundError(f"deployment {deploymentId!r} not found")
        workspace = repo.get_workspace(deployment["workspaceId"])
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"deployment {deploymentId!r} not found")
        return deployment

    @app.get("/api/v1/deployments/{deploymentId}/plan")
    def get_deployment_plan(
        deploymentId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        deployment = repo.get_deployment(deploymentId)
        if deployment is None:
            raise NotFoundError(f"deployment {deploymentId!r} not found")
        workspace = repo.get_workspace(deployment["workspaceId"])
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"deployment {deploymentId!r} not found")
        plan = repo.get_deployment_plan(deploymentId)
        if plan is None:
            raise NotFoundError(f"deployment plan for {deploymentId!r} not found")
        return plan

    @app.get("/api/v1/deployments/{deploymentId}/approvals")
    def list_deployment_approvals(
        deploymentId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        deployment = repo.get_deployment(deploymentId)
        if deployment is None:
            raise NotFoundError(f"deployment {deploymentId!r} not found")
        workspace = repo.get_workspace(deployment["workspaceId"])
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(f"deployment {deploymentId!r} not found")
        return repo.get_deployment_approvals(deploymentId)

    @app.get("/api/v1/workflows/instances")
    def list_workflow_instances(
        request: Request,
        deploymentId: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        if deploymentId is not None:
            deployment = repo.get_deployment(deploymentId)
            if deployment is None:
                raise NotFoundError(f"deployment {deploymentId!r} not found")
            workspace = repo.get_workspace(deployment["workspaceId"])
            project = repo.get_project(workspace["projectId"]) if workspace else None
            if project is None or not _project_accessible(
                authz, principal, project
            ):
                raise NotFoundError(f"deployment {deploymentId!r} not found")
            return repo.list_workflow_instances(deploymentId, limit=limit)
        accessible: list[dict[str, Any]] = []
        for instance in repo.list_workflow_instances(None, limit=500):
            workspace_id = instance.get("workspaceId")
            workspace = repo.get_workspace(str(workspace_id)) if workspace_id else None
            project = repo.get_project(workspace["projectId"]) if workspace else None
            if project is None or not _project_accessible(
                authz, principal, project
            ):
                continue
            accessible.append(instance)
            if len(accessible) >= limit:
                break
        return accessible

    @app.get("/api/v1/workflows/instances/{processInstanceId}")
    def get_workflow_instance(
        processInstanceId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.read")
        repo = _require_repository(request)
        instance = repo.get_workflow_instance(processInstanceId)
        if instance is None:
            raise NotFoundError(
                f"workflow instance {processInstanceId!r} not found"
            )
        workspace_id = instance.get("workspaceId")
        workspace = repo.get_workspace(str(workspace_id)) if workspace_id else None
        project = repo.get_project(workspace["projectId"]) if workspace else None
        if project is None or not _project_accessible(authz, principal, project):
            raise NotFoundError(
                f"workflow instance {processInstanceId!r} not found"
            )
        return instance

    @app.post("/api/v1/workflows/tasks/{taskId}/claim")
    def claim_workflow_task(
        taskId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        workflow = _require_workflow(request)
        return workflow.claim_task(
            principal, taskId, correlation_id=_correlation_id(request)
        )

    @app.post("/api/v1/workflows/tasks/{taskId}/unclaim")
    def unclaim_workflow_task(
        taskId: str,
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        workflow = _require_workflow(request)
        return workflow.unclaim_task(
            principal, taskId, correlation_id=_correlation_id(request)
        )

    @app.post("/api/v1/workflows/definitions", status_code=201)
    def deploy_workflow_definition(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        body = _validate_payload(
            payload,
            allowed={"processKey", "resourceName", "bpmnXml"},
            required={"bpmnXml"},
        )
        bpmn_xml = body.get("bpmnXml")
        if not isinstance(bpmn_xml, str) or not bpmn_xml.strip():
            raise ValidationError("bpmnXml is required")
        parsed = validate_bpmn_xml(bpmn_xml)
        process_key = body.get("processKey") or parsed["key"]
        if process_key != parsed["key"]:
            raise ValidationError(
                "processKey does not match BPMN process id",
                details=[
                    {
                        "path": "processKey",
                        "message": "processKey must equal the BPMN process id",
                    }
                ],
            )
        resource_name = body.get("resourceName") or f"{process_key}.bpmn20.xml"
        if not isinstance(resource_name, str) or len(resource_name) > 200:
            raise ValidationError("resourceName is invalid")
        workflow = _require_workflow(request)
        return workflow.deploy_definition(
            principal,
            process_key=process_key,
            resource_name=resource_name,
            bpmn_xml=bpmn_xml,
            correlation_id=_correlation_id(request),
        )

    @app.get("/api/v1/workflows/tasks")
    def list_workflow_tasks(
        request: Request,
        status: str | None = Query(default=None),
        principal: Principal = Depends(current_principal),
    ) -> list[dict[str, Any]]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        if status is not None and status not in ("open", "claimed", "completed"):
            raise ValidationError(
                "invalid task status",
                details=[
                    {
                        "path": "status",
                        "message": "status must be open, claimed or completed",
                    }
                ],
            )
        workflow = _require_workflow(request)
        return workflow.list_tasks(
            principal, status=status, correlation_id=_correlation_id(request)
        )

    @app.post("/api/v1/workflows/tasks/{taskId}/complete")
    def complete_workflow_task(
        taskId: str,
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "deployment.approve")
        body = _validate_payload(
            payload,
            allowed={"decision", "rationale", "variables"},
            required={"decision"},
        )
        decision = body.get("decision")
        if decision not in ("approve", "reject"):
            raise ValidationError(
                "decision must be approve or reject",
                details=[
                    {
                        "path": "decision",
                        "message": "decision must be approve or reject",
                    }
                ],
            )
        rationale = body.get("rationale")
        if rationale is not None and (
            not isinstance(rationale, str) or len(rationale) > 2000
        ):
            raise ValidationError("rationale is invalid")
        variables = body.get("variables")
        if variables is not None and not isinstance(variables, dict):
            raise ValidationError("variables must be an object")
        workflow = _require_workflow(request)
        return workflow.complete_task(
            principal,
            taskId,
            decision=decision,
            rationale=rationale,
            variables=variables,
            correlation_id=_correlation_id(request),
        )

    # ------------------------------------------------------------------
    # Git manifest sync and signed webhooks
    # ------------------------------------------------------------------
    @app.post("/api/v1/project-syncs", status_code=202)
    def sync_project_from_git(
        request: Request,
        payload: Any = Body(...),
        principal: Principal = Depends(current_principal),
    ) -> dict[str, Any]:
        authz: Authorizer = request.app.state.authorizer
        authz.require(principal, "asset.write")
        body = (
            dict(payload)
            if isinstance(payload, Mapping)
            else payload
        )
        service = _require_git_sync(request)
        return service.sync_project(
            principal,
            body,
            correlation_id=_correlation_id(request),
            via="api",
        )

    @app.post("/api/v1/git/webhooks/{provider}", status_code=202)
    async def receive_git_webhook(
        provider: str, request: Request
    ) -> dict[str, Any]:
        body = await request.body()
        headers = dict(request.headers)
        service = _require_git_sync(request)
        return service.process_webhook(
            provider,
            body,
            headers,
            correlation_id=_correlation_id(request),
        )

    return app


app = create_app()
