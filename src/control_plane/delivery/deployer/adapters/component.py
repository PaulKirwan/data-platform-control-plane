# @arch-rel: REL-DEPLOYER-DATAPLATFORM-08
# @arch-rel: REL-DEPLOYER-DEPLOYER-09
"""Component adapter managing Docker containers through the Portainer API.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-COMPONENTADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-08, REL-DEPLOYER-DEPLOYER-09

Creates/starts/replaces/deletes labelled containers for governed component
assets. Portainer credentials are exchanged for a short-lived token held only
in memory and never logged or included in error details.
"""
from __future__ import annotations

import json
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from ....core.errors import DomainError, ServiceUnavailableError, ValidationError
from ..planner import canonical_state, desired_component_state

__all__ = ["ComponentAdapter"]


class ComponentAdapter:
    adapter_name = "portainer_component"

    def __init__(
        self,
        *,
        portainer_url: str = "",
        username: str = "",
        password: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not portainer_url:
            raise ValueError("Portainer URL is required")
        self.portainer_url = portainer_url.rstrip("/")
        self.username = username
        self.password = password
        self.transport = transport
        self.timeout = timeout
        self._jwt: str | None = None
        self._endpoint_id: int | None = None

    # ------------------------------------------------------------------
    # Portainer HTTP helpers
    # ------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        authenticated: bool = True,
        allow_404: bool = False,
    ) -> httpx.Response | None:
        headers = {"Accept": "application/json"}
        if authenticated:
            headers["Authorization"] = f"Bearer {self._token()}"
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.request(
                    method,
                    f"{self.portainer_url}{path}",
                    json=json_body,
                    params=params,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "component adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "component adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "component adapter rejected Portainer credentials",
                code="adapter_unavailable",
            )
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                f"component adapter Portainer returned HTTP {response.status_code}",
            )
        return response

    @staticmethod
    def _json(response: httpx.Response | None, message: str) -> Any:
        if response is None or response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise DomainError(502, "adapter_error", message) from exc

    def _token(self) -> str:
        if self._jwt:
            return self._jwt
        response = self._request(
            "POST",
            "/api/auth",
            json_body={"Username": self.username, "Password": self.password},
            authenticated=False,
        )
        payload = self._json(
            response, "component adapter Portainer returned invalid auth response"
        )
        token = payload.get("jwt") if isinstance(payload, Mapping) else None
        if not isinstance(token, str) or not token:
            raise DomainError(
                502,
                "adapter_error",
                "component adapter Portainer returned no token",
            )
        self._jwt = token
        return token

    def _endpoint(self) -> int:
        if self._endpoint_id is not None:
            return self._endpoint_id
        response = self._request("GET", "/api/endpoints")
        endpoints = self._json(
            response, "component adapter Portainer returned invalid endpoints"
        )
        if not isinstance(endpoints, list):
            raise DomainError(
                502,
                "adapter_error",
                "component adapter Portainer returned invalid endpoints",
            )
        for endpoint in endpoints:
            if isinstance(endpoint, Mapping) and endpoint.get("Status") == 1 and endpoint.get("Id") is not None:
                self._endpoint_id = int(endpoint["Id"])
                return self._endpoint_id
        raise DomainError(
            502,
            "adapter_error",
            "component adapter Portainer has no active Docker endpoint",
        )

    def _docker_path(self, suffix: str) -> str:
        return f"/api/endpoints/{self._endpoint()}/docker{suffix}"

    def _inspect(self, container_id: str) -> dict[str, Any] | None:
        response = self._request(
            "GET",
            self._docker_path(f"/containers/{container_id}/json"),
            allow_404=True,
        )
        if response is None:
            return None
        payload = self._json(
            response, "component adapter Docker returned invalid container"
        )
        config = payload.get("Config") if isinstance(payload, Mapping) else None
        state = payload.get("State") if isinstance(payload, Mapping) else None
        if not isinstance(config, Mapping):
            raise DomainError(
                502,
                "adapter_error",
                "component adapter Docker returned invalid container",
            )
        labels = {
            str(key): str(value)
            for key, value in (config.get("Labels") or {}).items()
            if str(key).startswith("control-plane.")
        }
        return {
            "id": container_id,
            "name": str(payload.get("Name", "")).lstrip("/"),
            "image": str(config.get("Image", "")),
            "command": [str(item) for item in (config.get("Cmd") or [])],
            "labels": labels,
            "running": bool(
                isinstance(state, Mapping) and state.get("Running")
            ),
        }

    def _list_containers(self, asset_id: str) -> list[dict[str, Any]]:
        filters = json.dumps(
            {"label": [f"control-plane.asset-id={asset_id}"]},
            separators=(",", ":"),
        )
        response = self._request(
            "GET",
            self._docker_path("/containers/json"),
            params={"all": 1, "filters": filters},
        )
        summaries = self._json(
            response, "component adapter Docker returned invalid container list"
        )
        if not isinstance(summaries, list):
            raise DomainError(
                502,
                "adapter_error",
                "component adapter Docker returned invalid container list",
            )
        details = []
        for summary in summaries:
            if not isinstance(summary, Mapping) or not summary.get("Id"):
                continue
            detail = self._inspect(str(summary["Id"]))
            if detail is not None:
                details.append(detail)
        details.sort(key=lambda item: item["name"])
        return details

    def _state_from_containers(
        self, asset_id: str, details: list[Mapping[str, Any]]
    ) -> dict[str, Any] | None:
        if not details:
            return None
        first = details[0]
        labels = sorted(
            (str(key), str(value)) for key, value in first["labels"].items()
        )
        labels_dict = {key: value for key, value in labels}
        return canonical_state(
            {
                "component": {
                    "assetId": asset_id,
                    "runtime": labels_dict.get(
                        "control-plane.runtime", "container"
                    ),
                    "image": first["image"],
                    "command": list(first["command"]),
                    "replicas": len(details),
                    "labels": labels_dict,
                    "running": all(bool(item["running"]) for item in details),
                }
            }
        )

    # ------------------------------------------------------------------
    # Engine observe/converge contract
    # ------------------------------------------------------------------
    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("component adapter token is required")
        desired = desired_component_state(asset)
        return self._state_from_containers(
            str(desired["component"]["assetId"]),
            self._list_containers(str(desired["component"]["assetId"])),
        )

    def _remove(self, container_id: str) -> None:
        self._request(
            "DELETE",
            self._docker_path(f"/containers/{container_id}"),
            params={"force": "true"},
            allow_404=True,
        )

    def _start(self, container_id: str) -> None:
        self._request(
            "POST",
            self._docker_path(f"/containers/{container_id}/start"),
        )

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        observed_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("component adapter token is required")
        if desired_state is None:
            component = (
                observed_state.get("component")
                if isinstance(observed_state, Mapping)
                else None
            )
            if isinstance(component, Mapping) and component.get("assetId"):
                for detail in self._list_containers(str(component["assetId"])):
                    self._remove(detail["id"])
            return None
        target = desired_state.get("component")
        if not isinstance(target, Mapping) or not target.get("assetId"):
            raise ValidationError("component desired state is incomplete")
        asset_id = str(target["assetId"])
        details = self._list_containers(asset_id)
        target_labels = {str(k): str(v) for k, v in target["labels"].items()}
        specs_match = (
            len(details) == int(target["replicas"])
            and all(
                item["image"] == target["image"]
                and item["command"] == list(target["command"])
                and item["labels"] == target_labels
                for item in details
            )
        )
        if specs_match:
            for item in details:
                if not item["running"]:
                    self._start(item["id"])
            return canonical_state(desired_state)
        for item in details:
            self._remove(item["id"])
        for index in range(int(target["replicas"])):
            name = f"cp-comp-{asset_id}-{index}"
            response = self._request(
                "POST",
                self._docker_path("/containers/create"),
                params={"name": quote(name, safe="")},
                json_body={
                    "Image": target["image"],
                    "Cmd": list(target["command"]),
                    "Labels": target_labels,
                    "HostConfig": {
                        "AutoRemove": False,
                        "RestartPolicy": {"Name": "no"},
                    },
                },
            )
            created = self._json(
                response, "component adapter Docker returned invalid create response"
            )
            container_id = (
                created.get("Id") if isinstance(created, Mapping) else None
            )
            if not isinstance(container_id, str) or not container_id:
                raise DomainError(
                    502,
                    "adapter_error",
                    "component adapter Docker returned no container id",
                )
            self._start(container_id)
        return canonical_state(desired_state)
