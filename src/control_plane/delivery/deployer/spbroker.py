"""OAuth 2.0 client-credentials broker for product service principals.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER
# @arch-rel: REL-DEPLOYER-IDP-01

Obtains scoped product service-principal tokens from the platform OIDC
provider for backend/deployer execution. Credentials are resolved from
environment/secret configuration only, tokens are excluded from object repr,
and failures fail closed without leaking secrets.
"""
from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from typing import Callable, Mapping

import httpx

from ...core.errors import ServiceUnavailableError
from ...identity.oidc import Principal


@dataclass(frozen=True)
class ServicePrincipalToken:
    principal: Principal
    token: str = field(repr=False)
    expires_in: int = 300
    scope: str = ""
    token_type: str = "Bearer"
    provider_subject: str = ""


def _jwt_subject(token: str) -> str:
    parts = token.split(".")
    if len(parts) != 3:
        return ""
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode()).decode("utf-8"))
    except Exception:  # noqa: BLE001 - opaque non-JWT tokens fall back to local name
        return ""
    if isinstance(claims, Mapping) and isinstance(claims.get("sub"), str):
        return str(claims["sub"])
    return ""


class HttpServicePrincipalBroker:
    def __init__(
        self,
        *,
        token_url: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 5.0,
        credential_resolver: Callable[[str], tuple[str, str]] | None = None,
        secret_broker: object | None = None,
        scope: str = "openid groups",
    ) -> None:
        if not token_url:
            raise ValueError("token_url is required")
        self.token_url = token_url
        self.transport = transport
        self.timeout = timeout
        self._resolve = credential_resolver or self._environment_credentials
        self.secret_broker = secret_broker
        self.scope = scope

    @staticmethod
    def _environment_credentials(principal_name: str) -> tuple[str, str]:
        normalized = principal_name.upper().replace("-", "_")
        prefix = f"CONTROL_PLANE_SP_{normalized}"
        client_id = os.environ.get(f"{prefix}_CLIENT_ID", "")
        client_secret = os.environ.get(f"{prefix}_CLIENT_SECRET", "")
        if not client_id or not client_secret:
            raise ServiceUnavailableError(
                "product service-principal credentials are not configured",
                code="service_principal_unavailable",
            )
        return client_id, client_secret

    def token_for(
        self,
        principal_name: str,
        *,
        purpose: str,
        project_profile: str,
    ) -> ServicePrincipalToken:
        if self.secret_broker is not None:
            prefix = f"secret://control-plane/service-principals/{principal_name}"
            client_id = self.secret_broker.resolve(f"{prefix}/client-id")
            client_secret = self.secret_broker.resolve(
                f"{prefix}/client-secret"
            )
        else:
            client_id, client_secret = self._resolve(principal_name)
        requested_scope = self.scope
        logical_scope = f"control-plane:{project_profile} {purpose}"
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.post(
                    self.token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "scope": requested_scope,
                    },
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "identity provider unavailable",
                code="service_principal_unavailable",
            ) from exc
        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "service-principal token request failed",
                code="service_principal_unavailable",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "identity provider returned invalid token response",
                code="service_principal_unavailable",
            ) from exc
        access_token = payload.get("access_token") if isinstance(payload, Mapping) else None
        if not isinstance(access_token, str) or not access_token:
            raise ServiceUnavailableError(
                "identity provider returned no access token",
                code="service_principal_unavailable",
            )
        raw_expiry = payload.get("expires_in", 300) if isinstance(payload, Mapping) else 300
        try:
            expires_in = int(raw_expiry)
        except (TypeError, ValueError):
            expires_in = 300
        granted_scope = (
            str(payload.get("scope", logical_scope))
            if isinstance(payload, Mapping)
            else logical_scope
        )
        provider_subject = _jwt_subject(access_token) or principal_name
        principal = Principal(
            subject=principal_name,
            kind="service_principal",
            display_name=principal_name,
            groups=frozenset({project_profile}),
            audiences=frozenset({"control-plane"}),
        )
        return ServicePrincipalToken(
            principal=principal,
            token=access_token,
            expires_in=expires_in,
            scope=granted_scope,
            token_type=str(payload.get("token_type", "Bearer"))
            if isinstance(payload, Mapping)
            else "Bearer",
            provider_subject=provider_subject,
        )
