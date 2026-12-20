"""Provider-neutral secret broker client boundary.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-SPBROKER
# @arch-rel: REL-DEPLOYER-IDP-01

All secret/credential access goes through a broker API/sidecar contract
(``secret://...`` references) rather than an application embedding a specific
keyvault/OpenBao SDK. OpenBao is the first platform backend behind that broker;
swapping the provider only changes the broker implementation. The client fails
closed without leaking broker tokens or secret values in errors.
"""
from __future__ import annotations

import time
from typing import Callable, Mapping, Protocol

import httpx

from ..core.errors import ServiceUnavailableError, ValidationError


class SecretBroker(Protocol):
    def resolve(self, reference: str) -> str: ...


def validate_secret_reference(reference: str) -> str:
    if not isinstance(reference, str) or not reference.startswith("secret://"):
        raise ValidationError(
            "secret reference must start with secret://",
            details=[{"path": "reference", "message": "invalid secret reference"}],
        )
    path = reference[len("secret://"):]
    if (
        not path
        or ".." in path
        or path.startswith("/")
        or "\\" in path
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise ValidationError(
            "secret reference path is not safe",
            details=[{"path": "reference", "message": "unsafe secret reference"}],
        )
    return reference


class OidcClientCredentialsTokenSource:
    """Obtain and cache an OIDC client-credentials bearer token for the broker.

    Uses the configured service-principal client (for example
    ``svc-control-plane``) so the keyvault broker can authenticate the caller.
    Tokens and client secrets are never included in exceptions or repr output.
    """

    def __init__(
        self,
        *,
        token_url: str,
        client_id: str,
        client_secret: str,
        scope: str = "openid",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not token_url:
            raise ValueError("OIDC token URL is required")
        if not client_id:
            raise ValueError("OIDC client id is required")
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.scope = scope
        self.transport = transport
        self.timeout = timeout
        self._token: str = ""
        self._expires_at: float = 0.0

    def token(self) -> str:
        if self._token and time.monotonic() < self._expires_at - 10:
            return self._token
        if not self.client_secret:
            raise ServiceUnavailableError(
                "secret broker authentication is not configured",
                code="secret_broker_auth_unavailable",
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
                        "scope": self.scope,
                    },
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "secret broker authentication unavailable",
                code="secret_broker_auth_unavailable",
            ) from exc
        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "secret broker authentication failed",
                code="secret_broker_auth_unavailable",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "secret broker authentication returned invalid JSON",
                code="secret_broker_auth_unavailable",
            ) from exc
        token = payload.get("access_token") if isinstance(payload, Mapping) else None
        if not isinstance(token, str) or not token:
            raise ServiceUnavailableError(
                "secret broker authentication returned no token",
                code="secret_broker_auth_unavailable",
            )
        expires_in = (
            payload.get("expires_in", 300) if isinstance(payload, Mapping) else 300
        )
        self._token = token
        self._expires_at = time.monotonic() + max(
            30.0,
            float(expires_in) if isinstance(expires_in, (int, float)) else 300.0,
        )
        return token

    def __repr__(self) -> str:
        return (
            f"OidcClientCredentialsTokenSource(token_url={self.token_url!r}, "
            f"client_id={self.client_id!r})"
        )


class HttpSecretBrokerClient:
    def __init__(
        self,
        *,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 5.0,
        auth_token: Callable[[], str] | None = None,
        token_env: str = "SECRET_BROKER_TOKEN",
    ) -> None:
        if not base_url:
            raise ValueError("secret broker base_url is required")
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout
        self._auth_token = auth_token
        self._token_env = token_env

    def _token(self) -> str:
        if self._auth_token is not None:
            return self._auth_token()
        import os

        return os.environ.get(self._token_env, "")

    def resolve(self, reference: str) -> str:
        ref = validate_secret_reference(reference)
        headers = {"Accept": "application/json"}
        token = self._token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with httpx.Client(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
                transport=self.transport,
            ) as client:
                response = client.post(
                    "/v1/secrets/resolve", json={"reference": ref}
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "secret broker unavailable", code="secret_unavailable"
            ) from exc
        if response.status_code >= 500 or response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "secret broker unavailable", code="secret_unavailable"
            )
        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "secret reference is unavailable", code="secret_unavailable"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError(
                "secret broker returned invalid response",
                code="secret_unavailable",
            ) from exc
        value = payload.get("value") if isinstance(payload, dict) else None
        if not isinstance(value, str) or not value:
            raise ServiceUnavailableError(
                "secret broker returned no value", code="secret_unavailable"
            )
        return value
