# @arch-rel: REL-API-DB-06
"""Deployment target smoke validation across logical, compose and HTTP runtimes.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-TARGETS
# @arch-rel: REL-API-DB-06

Logical targets are healthy by definition. Compose targets are verified through
the Portainer Docker endpoint, while kubernetes/managed targets require a
configured HTTP healthUrl. Credentials are held only in memory and never
included in returned details.
"""
from __future__ import annotations

from typing import Any, Mapping

import httpx

__all__ = ["TargetSmokeValidator"]


class TargetSmokeValidator:
    def __init__(
        self,
        *,
        portainer_url: str = "",
        portainer_username: str = "",
        portainer_password: str = "",
        portainer_transport: httpx.BaseTransport | None = None,
        http_transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.portainer_url = portainer_url.rstrip("/") if portainer_url else ""
        self.portainer_username = portainer_username
        self.portainer_password = portainer_password
        self.portainer_transport = portainer_transport
        self.http_transport = http_transport
        self.timeout = timeout

    def _check_portainer(self) -> dict[str, Any]:
        if not self.portainer_url:
            return {"healthy": False, "details": {"reason": "portainer_unconfigured"}}
        try:
            with httpx.Client(
                transport=self.portainer_transport, timeout=self.timeout
            ) as client:
                auth = client.post(
                    f"{self.portainer_url}/api/auth",
                    json={
                        "Username": self.portainer_username,
                        "Password": self.portainer_password,
                    },
                    headers={"Accept": "application/json"},
                )
                if auth.status_code >= 400:
                    return {
                        "healthy": False,
                        "details": {
                            "reason": (
                                "portainer_auth_failed"
                                if auth.status_code in (401, 403)
                                else "portainer_unavailable"
                            )
                        },
                    }
                token = auth.json().get("jwt")
                endpoints = client.get(
                    f"{self.portainer_url}/api/endpoints",
                    headers={"Authorization": f"Bearer {token}"},
                )
                if endpoints.status_code >= 400:
                    return {
                        "healthy": False,
                        "details": {"reason": "portainer_unavailable"},
                    }
                active = [
                    item
                    for item in endpoints.json()
                    if isinstance(item, Mapping) and item.get("Status") == 1
                ]
                if not active:
                    return {
                        "healthy": False,
                        "details": {"reason": "no_active_endpoint"},
                    }
                return {
                    "healthy": True,
                    "details": {"endpointId": active[0].get("Id")},
                }
        except (httpx.HTTPError, ValueError):
            return {"healthy": False, "details": {"reason": "portainer_unavailable"}}

    def _check_http(self, url: str) -> dict[str, Any]:
        try:
            with httpx.Client(
                transport=self.http_transport, timeout=self.timeout
            ) as client:
                response = client.get(url)
            if 200 <= response.status_code < 300:
                return {"healthy": True, "details": {"status": response.status_code}}
            return {
                "healthy": False,
                "details": {"reason": "health_check_failed", "status": response.status_code},
            }
        except (httpx.HTTPError, ValueError):
            return {"healthy": False, "details": {"reason": "health_check_failed"}}

    def check(self, target: Mapping[str, Any]) -> dict[str, Any]:
        kind = str(target.get("kind") or "logical")
        if kind == "logical":
            return {"healthy": True, "details": {"kind": "logical"}}
        if kind == "compose":
            return self._check_portainer()
        configuration = target.get("configuration")
        if not isinstance(configuration, Mapping):
            configuration = {}
        health_url = configuration.get("healthUrl")
        if not isinstance(health_url, str) or not health_url:
            return {"healthy": False, "details": {"reason": "health_url_missing"}}
        return self._check_http(health_url)
