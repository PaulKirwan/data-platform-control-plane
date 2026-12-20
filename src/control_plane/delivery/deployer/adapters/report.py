# @arch-rel: REL-DEPLOYER-DATAPLATFORM-05
# @arch-rel: REL-DEPLOYER-DEPLOYER-06
"""Report adapter for Grafana dashboards and Metabase saved questions.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-REPORTADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-05, REL-DEPLOYER-DEPLOYER-06

Manages governed report assets: `dashboard`/`export` reports become Grafana
dashboards in the Platform folder; `question` reports become Metabase saved
questions in the Cube semantic-layer database using a required native query.
Grafana Basic/Bearer auth and Metabase session auth are derived from
environment/secret-broker references only and are never logged or included in
error details. Failures fail closed.
"""
from __future__ import annotations

import base64
from typing import Any, Mapping, Sequence

import httpx

from ....core.errors import (
    DomainError,
    ServiceUnavailableError,
    ValidationError,
)
from ..planner import canonical_state, desired_report_state

__all__ = ["ReportBiAdapter"]


class ReportBiAdapter:
    """Engine adapter implementing observe/converge for report assets."""

    adapter_name = "grafana_metabase"

    def __init__(
        self,
        *,
        grafana_url: str = "",
        metabase_url: str = "",
        grafana_token: str = "",
        grafana_username: str = "",
        grafana_password: str = "",
        metabase_username: str = "",
        metabase_password: str = "",
        grafana_transport: httpx.BaseTransport | None = None,
        metabase_transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not grafana_url:
            raise ValueError("Grafana URL is required")
        if not metabase_url:
            raise ValueError("Metabase URL is required")
        self.grafana_url = grafana_url.rstrip("/")
        self.metabase_url = metabase_url.rstrip("/")
        self.grafana_token = grafana_token
        self.grafana_username = grafana_username
        self.grafana_password = grafana_password
        self.metabase_username = metabase_username
        self.metabase_password = metabase_password
        self.grafana_transport = grafana_transport
        self.metabase_transport = metabase_transport
        self.timeout = timeout
        self._metabase_session_id: str | None = None

    # ------------------------------------------------------------------
    # HTTP / auth helpers
    # ------------------------------------------------------------------
    def _http(
        self,
        base_url: str,
        transport: httpx.BaseTransport | None,
        method: str,
        path: str,
        *,
        headers: Mapping[str, str],
        json_body: Mapping[str, Any] | None = None,
        allow_404: bool = False,
        service: str,
    ) -> httpx.Response | None:
        try:
            with httpx.Client(transport=transport, timeout=self.timeout) as client:
                response = client.request(
                    method,
                    f"{base_url}{path}",
                    json=json_body,
                    headers=dict(headers),
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "report adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "report adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                f"report adapter rejected {service} credentials",
                code="adapter_unavailable",
            )
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                f"report adapter {service} returned HTTP {response.status_code}",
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

    def _grafana_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.grafana_token:
            headers["Authorization"] = f"Bearer {self.grafana_token}"
        elif self.grafana_username or self.grafana_password:
            raw = f"{self.grafana_username}:{self.grafana_password}".encode(
                "utf-8"
            )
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
        return self._http(
            self.grafana_url,
            self.grafana_transport,
            method,
            path,
            headers=self._grafana_headers(),
            json_body=json_body,
            allow_404=allow_404,
            service="Grafana",
        )

    def _metabase_session(self) -> str:
        if self._metabase_session_id:
            return self._metabase_session_id
        if not self.metabase_username or not self.metabase_password:
            raise ValidationError(
                "report adapter Metabase credentials are required for question reports"
            )
        response = self._http(
            self.metabase_url,
            self.metabase_transport,
            "POST",
            "/api/session",
            headers={"Accept": "application/json"},
            json_body={
                "username": self.metabase_username,
                "password": self.metabase_password,
            },
            service="Metabase",
        )
        payload = self._json(
            response, "report adapter Metabase returned invalid session"
        )
        session_id = payload.get("id") if isinstance(payload, Mapping) else None
        if not isinstance(session_id, str) or not session_id:
            raise DomainError(
                502,
                "adapter_error",
                "report adapter Metabase returned no session id",
            )
        self._metabase_session_id = session_id
        return session_id

    def _metabase_request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        allow_404: bool = False,
    ) -> httpx.Response | None:
        session_id = self._metabase_session()
        return self._http(
            self.metabase_url,
            self.metabase_transport,
            method,
            path,
            headers={
                "Accept": "application/json",
                "X-Metabase-Session": session_id,
            },
            json_body=json_body,
            allow_404=allow_404,
            service="Metabase",
        )

    # ------------------------------------------------------------------
    # Grafana observation/convergence
    # ------------------------------------------------------------------
    def _resolve_folder_uid(self, title: str) -> str:
        response = self._grafana_request("GET", "/api/folders?limit=1000")
        folders = self._json(
            response, "report adapter Grafana returned invalid folders"
        )
        if not isinstance(folders, list):
            raise DomainError(
                502, "adapter_error", "report adapter Grafana returned invalid folders"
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
            f"report adapter Grafana folder {title!r} was not found",
        )

    def _observe_dashboard(self, uid: str) -> dict[str, Any] | None:
        response = self._grafana_request(
            "GET", f"/api/dashboards/uid/{uid}", allow_404=True
        )
        if response is None:
            return None
        payload = self._json(
            response, "report adapter Grafana returned invalid dashboard"
        )
        dashboard = payload.get("dashboard") if isinstance(payload, Mapping) else None
        meta = payload.get("meta") if isinstance(payload, Mapping) else None
        if not isinstance(dashboard, Mapping):
            raise DomainError(
                502,
                "adapter_error",
                "report adapter Grafana returned invalid dashboard",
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
                "refresh": dashboard.get("refresh") or "",
                "templating": dashboard.get("templating") or {"list": []},
                "panels": dashboard.get("panels") or [],
            }
        )

    def _ensure_dashboard(self, target: Mapping[str, Any]) -> None:
        folder_title = str(target.get("folderTitle") or "Platform")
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

    def _delete_dashboard(self, uid: str) -> None:
        self._grafana_request(
            "DELETE", f"/api/dashboards/uid/{uid}", allow_404=True
        )

    # ------------------------------------------------------------------
    # Metabase observation/convergence
    # ------------------------------------------------------------------
    def _metabase_databases(self) -> dict[int, str]:
        response = self._metabase_request("GET", "/api/database")
        payload = self._json(
            response, "report adapter Metabase returned invalid databases"
        )
        records = payload.get("data") if isinstance(payload, Mapping) else None
        if not isinstance(records, list):
            raise DomainError(
                502,
                "adapter_error",
                "report adapter Metabase returned invalid databases",
            )
        return {
            int(item["id"]): str(item.get("name"))
            for item in records
            if isinstance(item, Mapping) and "id" in item
        }

    def _metabase_database_id(self, name: str) -> int:
        for database_id, database_name in self._metabase_databases().items():
            if database_name == name:
                return database_id
        raise DomainError(
            502,
            "adapter_error",
            f"report adapter Metabase database {name!r} was not found",
        )

    def _card_state(
        self, card: Mapping[str, Any], databases: Mapping[int, str]
    ) -> dict[str, Any]:
        dataset_query = (
            card.get("dataset_query")
            if isinstance(card.get("dataset_query"), Mapping)
            else {}
        )
        database_id = dataset_query.get("database")
        query: Any = None
        native = dataset_query.get("native")
        if isinstance(native, Mapping):
            query = native.get("query")
        if query is None:
            stages = dataset_query.get("stages")
            if isinstance(stages, list):
                for stage in stages:
                    if not isinstance(stage, Mapping):
                        continue
                    stage_native = stage.get("native")
                    if isinstance(stage_native, str):
                        query = stage_native
                        break
                    if isinstance(stage_native, Mapping) and stage_native.get(
                        "query"
                    ) is not None:
                        query = stage_native.get("query")
                        break
        try:
            database_name = databases.get(int(database_id))
        except (TypeError, ValueError):
            database_name = None
        return canonical_state(
            {
                "name": card.get("name"),
                "description": card.get("description"),
                "display": card.get("display"),
                "databaseName": database_name,
                "query": query,
            }
        )

    def _find_card_id(self, names: Sequence[str]) -> int | None:
        response = self._metabase_request("GET", "/api/card")
        cards = self._json(
            response, "report adapter Metabase returned invalid cards"
        )
        if not isinstance(cards, list):
            raise DomainError(
                502, "adapter_error", "report adapter Metabase returned invalid cards"
            )
        wanted = [name for name in names if name]
        for name in wanted:
            matches = [
                card
                for card in cards
                if isinstance(card, Mapping)
                and card.get("name") == name
                and not card.get("archived")
                and card.get("id") is not None
            ]
            if matches:
                matches.sort(key=lambda item: int(item["id"]))
                return int(matches[0]["id"])
        return None

    def _observe_card(
        self, card_id: int, databases: Mapping[int, str] | None = None
    ) -> dict[str, Any] | None:
        response = self._metabase_request(
            "GET", f"/api/card/{card_id}", allow_404=True
        )
        if response is None:
            return None
        card = self._json(
            response, "report adapter Metabase returned invalid card"
        )
        if not isinstance(card, Mapping):
            raise DomainError(
                502, "adapter_error", "report adapter Metabase returned invalid card"
            )
        databases = databases if databases is not None else self._metabase_databases()
        return self._card_state(card, databases)

    def _observe_card_by_name(self, name: str) -> dict[str, Any] | None:
        card_id = self._find_card_id([name])
        if card_id is None:
            return None
        return self._observe_card(card_id)

    def _ensure_card(
        self, target: Mapping[str, Any], existing_id: int | None
    ) -> None:
        database_id = self._metabase_database_id(str(target["databaseName"]))
        body = {
            "name": target.get("name"),
            "description": target.get("description"),
            "display": target.get("display") or "table",
            "visualization_settings": {},
            "dataset_query": {
                "database": database_id,
                "type": "native",
                "native": {"query": target.get("query")},
            },
        }
        if existing_id is None:
            self._metabase_request("POST", "/api/card", json_body=body)
        else:
            self._metabase_request(
                "PUT", f"/api/card/{existing_id}", json_body=body
            )

    def _delete_card(self, names: Sequence[str]) -> None:
        card_id = self._find_card_id(names)
        if card_id is not None:
            self._metabase_request(
                "DELETE", f"/api/card/{card_id}", allow_404=True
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
            raise ValidationError("report adapter token is required")
        desired = desired_report_state(asset)
        if desired["resource"] == "grafana_dashboard":
            dashboard = self._observe_dashboard(desired["dashboard"]["uid"])
            if dashboard is None:
                return None
            return canonical_state(
                {
                    "format": desired["format"],
                    "resource": "grafana_dashboard",
                    "dashboard": dashboard,
                }
            )
        if desired["resource"] == "metabase_card":
            card = self._observe_card_by_name(desired["card"]["name"])
            if card is None:
                return None
            return canonical_state(
                {
                    "format": "question",
                    "resource": "metabase_card",
                    "card": card,
                }
            )
        raise ValidationError(
            f"unsupported report resource {desired.get('resource')!r}"
        )

    def _delete_observed(self, observed: Mapping[str, Any]) -> None:
        resource = observed.get("resource")
        if resource == "grafana_dashboard":
            dashboard = observed.get("dashboard")
            if isinstance(dashboard, Mapping) and dashboard.get("uid"):
                self._delete_dashboard(str(dashboard["uid"]))
        elif resource == "metabase_card":
            card = observed.get("card")
            if isinstance(card, Mapping) and card.get("name"):
                self._delete_card([str(card["name"])])

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        observed_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("report adapter token is required")
        if desired_state is None:
            if observed_state is not None:
                self._delete_observed(observed_state)
            return None
        if (
            observed_state is not None
            and observed_state.get("resource") != desired_state.get("resource")
        ):
            self._delete_observed(observed_state)
        resource = desired_state.get("resource")
        if resource == "grafana_dashboard":
            target = desired_state.get("dashboard")
            if not isinstance(target, Mapping) or not target.get("uid"):
                raise ValidationError("report dashboard desired state is incomplete")
            live = self._observe_dashboard(str(target["uid"]))
            if canonical_state(live) != canonical_state(target):
                self._ensure_dashboard(target)
            return canonical_state(desired_state)
        if resource == "metabase_card":
            target = desired_state.get("card")
            if not isinstance(target, Mapping) or not target.get("name"):
                raise ValidationError("report card desired state is incomplete")
            names = [str(target["name"])]
            if (
                isinstance(observed_state, Mapping)
                and observed_state.get("resource") == "metabase_card"
                and isinstance(observed_state.get("card"), Mapping)
            ):
                names.append(str(observed_state["card"].get("name") or ""))
            existing_id = self._find_card_id(names)
            current = (
                self._observe_card(existing_id)
                if existing_id is not None
                else None
            )
            if canonical_state(current) != canonical_state(target):
                self._ensure_card(target, existing_id)
            return canonical_state(desired_state)
        raise ValidationError(f"unsupported report resource {resource!r}")
