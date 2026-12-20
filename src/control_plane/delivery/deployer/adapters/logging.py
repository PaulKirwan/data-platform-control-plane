# @arch-rel: REL-DEPLOYER-DATAPLATFORM-04
# @arch-rel: REL-DEPLOYER-DEPLOYER-05
"""Logging sink adapter for telemetry Kafka topics and Grafana dashboards.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-LOGGINGADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-04, REL-DEPLOYER-DEPLOYER-05

Maps governed logging datasets (`platform.<signal>`) to the platform telemetry
topic `telemetry.live.<signal>` and observability table `obs.<signal>`, ensures
topic retention/cleanup settings and manages a deterministic Grafana dashboard
with governance metadata and a text panel describing the sink. Grafana
credentials are supplied from environment/secret-broker references only and are
never logged or included in error details. Failures fail closed.
"""
from __future__ import annotations

import base64
from typing import Any, Mapping

import httpx

from ....core.errors import (
    DomainError,
    ServiceUnavailableError,
    ValidationError,
)
from ..planner import canonical_state, desired_logging_state
from .stream import KafkaPythonAdmin

__all__ = ["LoggingGrafanaAdapter"]


class LoggingGrafanaAdapter:
    """Engine adapter implementing observe/converge for logging assets."""

    adapter_name = "grafana_logging"

    def __init__(
        self,
        *,
        kafka_bootstrap_servers: str = "",
        grafana_url: str = "",
        kafka_admin: Any | None = None,
        grafana_token: str = "",
        username: str = "",
        password: str = "",
        folder_title: str = "Platform",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if kafka_admin is None:
            if not kafka_bootstrap_servers:
                raise ValueError("Kafka bootstrap servers are required")
            kafka_admin = KafkaPythonAdmin(
                kafka_bootstrap_servers, timeout=timeout
            )
        if not grafana_url:
            raise ValueError("Grafana URL is required")
        self.kafka_admin = kafka_admin
        self.grafana_url = grafana_url.rstrip("/")
        self.grafana_token = grafana_token
        self.username = username
        self.password = password
        self.folder_title = folder_title
        self.transport = transport
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Error-mapping and auth helpers
    # ------------------------------------------------------------------
    def _kafka_call(self, operation: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(self.kafka_admin, operation)(*args, **kwargs)
        except (DomainError, ValidationError):
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed, redacted detail
            raise ServiceUnavailableError(
                "logging adapter unavailable", code="adapter_unavailable"
            ) from exc

    def _grafana_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.grafana_token:
            headers["Authorization"] = f"Bearer {self.grafana_token}"
        elif self.username or self.password:
            raw = f"{self.username}:{self.password}".encode("utf-8")
            headers["Authorization"] = (
                "Basic " + base64.b64encode(raw).decode("ascii")
            )
        return headers

    def _grafana_request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        allow_404: bool = False,
    ) -> httpx.Response | None:
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.request(
                    method,
                    f"{self.grafana_url}{path}",
                    json=json_body,
                    headers=self._grafana_headers(),
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "logging adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "logging adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "logging adapter rejected Grafana credentials",
                code="adapter_unavailable",
            )
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                f"logging adapter Grafana returned HTTP {response.status_code}",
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

    # ------------------------------------------------------------------
    # Observation
    # ------------------------------------------------------------------
    def _observe_topic(self, name: str) -> dict[str, Any] | None:
        state = self._kafka_call("observe_topic", name)
        if not state:
            return None
        return {
            "name": name,
            "retentionMs": int(state["retentionMs"]),
            "cleanupPolicy": str(state["cleanupPolicy"]),
        }

    def _resolve_folder_uid(self, title: str) -> str:
        response = self._grafana_request("GET", "/api/folders?limit=1000")
        folders = self._json(
            response, "logging adapter Grafana returned invalid folders"
        )
        if not isinstance(folders, list):
            raise DomainError(
                502, "adapter_error", "logging adapter Grafana returned invalid folders"
            )
        for folder in folders:
            if (
                isinstance(folder, Mapping)
                and str(folder.get("title")) == title
                and folder.get("uid")
            ):
                return str(folder["uid"])
        raise DomainError(
            502,
            "adapter_error",
            f"logging adapter Grafana folder {title!r} was not found",
        )

    def _observe_dashboard(self, uid: str) -> dict[str, Any] | None:
        response = self._grafana_request(
            "GET", f"/api/dashboards/uid/{uid}", allow_404=True
        )
        if response is None:
            return None
        payload = self._json(
            response, "logging adapter Grafana returned invalid dashboard"
        )
        if not isinstance(payload, Mapping):
            raise DomainError(
                502, "adapter_error", "logging adapter Grafana returned invalid dashboard"
            )
        dashboard = payload.get("dashboard")
        meta = payload.get("meta")
        if not isinstance(dashboard, Mapping):
            raise DomainError(
                502, "adapter_error", "logging adapter Grafana returned invalid dashboard"
            )
        return canonical_state(
            {
                "uid": dashboard.get("uid"),
                "title": dashboard.get("title"),
                "description": dashboard.get("description"),
                "tags": sorted(str(tag) for tag in (dashboard.get("tags") or [])),
                "folderTitle": (
                    str(meta.get("folderTitle"))
                    if isinstance(meta, Mapping) and meta.get("folderTitle")
                    else None
                ),
                "schemaVersion": dashboard.get("schemaVersion"),
                "panels": dashboard.get("panels") or [],
            }
        )

    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("logging adapter token is required")
        desired = desired_logging_state(asset)
        topic_state = self._observe_topic(desired["topic"]["name"])
        dashboard_state = self._observe_dashboard(
            desired["dashboard"]["uid"]
        )
        if topic_state is None and dashboard_state is None:
            return None
        return canonical_state(
            {
                "topic": topic_state,
                "observabilityTable": desired["observabilityTable"],
                "dashboard": dashboard_state,
            }
        )

    # ------------------------------------------------------------------
    # Convergence
    # ------------------------------------------------------------------
    def _ensure_topic(
        self,
        target: Mapping[str, Any],
        live_raw: Mapping[str, Any] | None,
    ) -> None:
        name = str(target["name"])
        if live_raw is None:
            self._kafka_call(
                "create_topic",
                name,
                partitions=1,
                retention_ms=int(target["retentionMs"]),
                cleanup_policy=str(target["cleanupPolicy"]),
            )
            return
        if (
            int(live_raw.get("retentionMs", 0)) != int(target["retentionMs"])
            or str(live_raw.get("cleanupPolicy", ""))
            != str(target["cleanupPolicy"])
        ):
            self._kafka_call(
                "update_topic",
                name,
                partitions=int(live_raw.get("partitions", 1)),
                retention_ms=int(target["retentionMs"]),
                cleanup_policy=str(target["cleanupPolicy"]),
            )

    def _ensure_dashboard(self, target: Mapping[str, Any]) -> None:
        uid = str(target["uid"])
        folder_title = str(target.get("folderTitle") or self.folder_title)
        folder_uid = self._resolve_folder_uid(folder_title)
        dashboard_body = {
            key: value
            for key, value in target.items()
            if key != "folderTitle"
        }
        dashboard_body["version"] = 0
        self._grafana_request(
            "POST",
            "/api/dashboards/db",
            json_body={
                "dashboard": dashboard_body,
                "overwrite": True,
                "folderUid": folder_uid,
            },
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
            raise ValidationError("logging adapter token is required")
        target_topic = (
            desired_state.get("topic") if desired_state is not None else None
        )
        target_table = (
            desired_state.get("observabilityTable")
            if desired_state is not None
            else None
        )
        target_dashboard = (
            desired_state.get("dashboard") if desired_state is not None else None
        )
        observed_topic = (
            observed_state.get("topic") if observed_state is not None else None
        )
        observed_dashboard = (
            observed_state.get("dashboard")
            if observed_state is not None
            else None
        )
        live_topic_name = None
        if isinstance(target_topic, Mapping) and target_topic.get("name"):
            live_topic_name = str(target_topic["name"])
        elif isinstance(observed_topic, Mapping) and observed_topic.get("name"):
            live_topic_name = str(observed_topic["name"])
        live_dashboard_uid = None
        if isinstance(target_dashboard, Mapping) and target_dashboard.get("uid"):
            live_dashboard_uid = str(target_dashboard["uid"])
        elif isinstance(observed_dashboard, Mapping) and observed_dashboard.get("uid"):
            live_dashboard_uid = str(observed_dashboard["uid"])
        live_topic_raw = (
            self._kafka_call("observe_topic", live_topic_name)
            if live_topic_name
            else None
        )
        live_dashboard = (
            self._observe_dashboard(live_dashboard_uid)
            if live_dashboard_uid
            else None
        )
        if desired_state is None:
            if live_dashboard is not None and live_dashboard_uid:
                self._grafana_request(
                    "DELETE",
                    f"/api/dashboards/uid/{live_dashboard_uid}",
                    allow_404=True,
                )
            if live_topic_raw is not None and live_topic_name:
                self._kafka_call("delete_topic", live_topic_name)
            return None
        if target_topic is not None:
            self._ensure_topic(target_topic, live_topic_raw)
        elif live_topic_raw is not None and live_topic_name:
            self._kafka_call("delete_topic", live_topic_name)
        if target_dashboard is not None:
            current_managed = live_dashboard
            if canonical_state(current_managed) != canonical_state(
                target_dashboard
            ):
                self._ensure_dashboard(target_dashboard)
        elif live_dashboard is not None and live_dashboard_uid:
            self._grafana_request(
                "DELETE",
                f"/api/dashboards/uid/{live_dashboard_uid}",
                allow_404=True,
            )
        if target_topic is None and target_dashboard is None and target_table is None:
            return None
        return canonical_state(
            {
                "topic": canonical_state(target_topic),
                "observabilityTable": target_table,
                "dashboard": canonical_state(target_dashboard),
            }
        )
