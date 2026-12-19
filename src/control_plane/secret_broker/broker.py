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

from typing import Callable, Protocol
from pathlib import PurePosixPath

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
    if not path or ".." in path or path.startswith("/") or "\\" in path:
        raise ValidationError(
            "secret reference path is not safe",
            details=[{"path": "reference", "message": "unsafe secret reference"}],
        )
    candidate = PurePosixPath(path)
    if any(part in ("", ".", "..") for part in candidate.parts):
        raise ValidationError("secret reference path is not safe")
    return reference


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
