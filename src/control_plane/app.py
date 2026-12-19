"""FastAPI application for the control-plane Stage 1 baseline.

# @arch-id: SYS-CONTROL-PLANE.CNT-API

Provides:
- OIDC bearer authentication and security-group -> project-profile permissions;
- server-side authorization checks (the UI is only a projection);
- immutable audit records with initiator/executed-as attribution and redaction;
- OTLP logs, metrics and traces emitted fail-open for every request.

Domain resources (projects, workspaces, assets, deployments) arrive in
Stages 2-4; this baseline establishes identity, access control, audit and
telemetry as the foundation every later endpoint inherits.
"""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse

from . import __version__
from .audit import AuditRecorder, AuditStore, JsonlAuditStore, MemoryAuditStore
from .config import Settings
from .identity import AuthError, OIDCVerifier, Principal
from .profiles import ProfileRegistry, load_profile_registry
from .rbac import Authorizer, PermissionDenied
from .telemetry import OTLPEmitter


def create_app(
    settings: Settings | None = None,
    *,
    verifier: OIDCVerifier | None = None,
    profile_registry: ProfileRegistry | None = None,
    audit_store: AuditStore | None = None,
    telemetry: OTLPEmitter | None = None,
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

    app = FastAPI(
        title="Data Platform Control Plane API",
        version=__version__,
        description=(
            "Stage 1 baseline: OIDC identity, security-group/project-profile "
            "authorization, audit and OTLP telemetry."
        ),
    )
    app.state.settings = settings
    app.state.verifier = verifier
    app.state.profile_registry = registry
    app.state.authorizer = authorizer
    app.state.audit_store = audit_store
    app.state.audit = audit
    app.state.telemetry = emitter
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

    @app.get("/health")
    def health(request: Request) -> dict[str, Any]:
        current: Settings = request.app.state.settings
        return {
            "status": "ok",
            "service": current.service_name,
            "version": __version__,
            "environment": current.environment,
        }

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

    return app


app = create_app()
