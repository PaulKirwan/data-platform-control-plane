# @arch-rel: REL-DEPLOYER-DEPLOYER-03
"""Unity Catalog / Iceberg REST database adapter.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-01, REL-DEPLOYER-DEPLOYER-03

Observes and converges governed database tables through Unity Catalog REST as
the product service principal: ensures schema, creates/updates table metadata
including classification/contract/schema-version properties and applies table
grants. Converge is idempotent and supports restoring a prior snapshot or
dropping a table created by an apply for rollback. Tokens are passed per call
and never included in errors or logs.
"""
from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import quote

import httpx

from ...core.errors import DomainError, ServiceUnavailableError, ValidationError
from ..planner import canonical_state


class UnityCatalogAdapter:
    def __init__(
        self,
        *,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not base_url:
            raise ValueError("Unity Catalog base URL is required")
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout

    def _client(self, token: str) -> httpx.Client:
        if not token:
            raise ValidationError("database adapter token is required")
        return httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            timeout=self.timeout,
            transport=self.transport,
        )

    @staticmethod
    def _send(
        client: httpx.Client,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        allow_404: bool = False,
        allow_409: bool = False,
    ) -> httpx.Response:
        try:
            response = client.request(method, path, json=json_body)
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "database adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "database adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "database adapter rejected service-principal credentials",
                code="adapter_unavailable",
            )
        if response.status_code == 404 and allow_404:
            return response
        if response.status_code == 409 and allow_409:
            return response
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                f"database adapter returned HTTP {response.status_code}",
            )
        return response

    @staticmethod
    def _payload(response: httpx.Response) -> Any:
        if response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise DomainError(
                502, "adapter_error", "database adapter returned invalid JSON"
            ) from exc

    @staticmethod
    def _full_name(catalog: str, schema: str, table: str) -> str:
        return f"{catalog}.{schema}.{table}"

    def _observe_grants(self, client: httpx.Client, full_name: str) -> dict[str, list[str]]:
        response = self._send(
            client,
            "GET",
            f"/permissions/table/{full_name}",
            allow_404=True,
        )
        if response.status_code == 404:
            return {}
        payload = self._payload(response)
        assignments = (
            payload.get("privilege_assignments")
            if isinstance(payload, dict)
            else payload
        )
        if not isinstance(assignments, list):
            raise DomainError(
                502,
                "adapter_error",
                "database adapter returned invalid permissions response",
            )
        grants: dict[str, list[str]] = {}
        for assignment in assignments:
            if not isinstance(assignment, Mapping):
                continue
            principal = assignment.get("principal")
            privileges = assignment.get("privileges")
            if isinstance(principal, str) and isinstance(privileges, list):
                grants[principal] = sorted(str(item) for item in privileges)
        return grants

    def observe(
        self, asset: Mapping[str, Any], *, token: str
    ) -> dict[str, Any] | None:
        config = asset.get("configuration") or {}
        catalog = str(config.get("catalog", ""))
        schema = str(config.get("schema", ""))
        table = str(config.get("table", ""))
        full_name = self._full_name(catalog, schema, table)
        with self._client(token) as client:
            response = self._send(
                client,
                "GET",
                f"/tables/{full_name}",
                allow_404=True,
            )
            if response.status_code == 404:
                return None
            payload = self._payload(response)
            if not isinstance(payload, dict):
                raise DomainError(
                    502,
                    "adapter_error",
                    "database adapter returned invalid table response",
                )
            properties = payload.get("properties") or {}
            if not isinstance(properties, dict):
                raise DomainError(
                    502,
                    "adapter_error",
                    "database adapter returned invalid table properties",
                )
            grants = self._observe_grants(client, full_name)
        return canonical_state(
            {
                "catalog": catalog,
                "schema": schema,
                "table": table,
                "owner": payload.get("owner"),
                "location": payload.get("storage_location")
                or payload.get("location"),
                "properties": dict(properties),
                "grants": grants,
            }
        )

    @staticmethod
    def _permission_changes(
        current_grants: Mapping[str, Any],
        desired_grants: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        changes: list[dict[str, Any]] = []
        principals = sorted(set(current_grants) | set(desired_grants))
        for principal in principals:
            current = set(str(item) for item in current_grants.get(principal, []))
            desired = set(str(item) for item in desired_grants.get(principal, []))
            add = sorted(desired - current)
            remove = sorted(current - desired)
            if not add and not remove:
                continue
            change: dict[str, Any] = {"principal": principal}
            if add:
                change["add"] = add
            if remove:
                change["remove"] = remove
            changes.append(change)
        return changes

    def _apply_permissions(
        self,
        client: httpx.Client,
        full_name: str,
        current_grants: Mapping[str, Any],
        desired_grants: Mapping[str, Any],
    ) -> None:
        changes = self._permission_changes(current_grants, desired_grants)
        if not changes:
            return
        self._send(
            client,
            "PATCH",
            f"/permissions/table/{full_name}",
            json_body={"changes": changes},
        )

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        current_state: Mapping[str, Any] | None,
        *,
        token: str,
    ) -> dict[str, Any] | None:
        if desired_state is None:
            if current_state is None:
                return None
            catalog = str(current_state.get("catalog", ""))
            schema = str(current_state.get("schema", ""))
            table = str(current_state.get("table", ""))
            full_name = self._full_name(catalog, schema, table)
            with self._client(token) as client:
                self._send(
                    client,
                    "DELETE",
                    f"/tables/{full_name}",
                    allow_404=True,
                )
            return None

        desired = canonical_state(desired_state)
        assert desired is not None
        current = canonical_state(current_state)
        if current is not None and current == desired:
            return current
        catalog = str(desired.get("catalog", ""))
        schema = str(desired.get("schema", ""))
        table = str(desired.get("table", ""))
        full_name = self._full_name(catalog, schema, table)
        desired_grants = desired.get("grants") or {}
        with self._client(token) as client:
            if current is None:
                self._send(
                    client,
                    "POST",
                    "/schemas",
                    json_body={
                        "name": schema,
                        "catalog_name": catalog,
                        "comment": "Managed by the data platform control plane",
                    },
                    allow_409=True,
                )
                table_body: dict[str, Any] = {
                    "name": table,
                    "catalog_name": catalog,
                    "schema_name": schema,
                    "table_type": (
                        "EXTERNAL" if desired.get("location") else "MANAGED"
                    ),
                    "properties": desired.get("properties") or {},
                    "owner": desired.get("owner"),
                }
                if desired.get("location"):
                    table_body["storage_location"] = desired["location"]
                    table_body["data_source_formats"] = ["ICEBERG"]
                self._send(
                    client,
                    "POST",
                    "/tables",
                    json_body=table_body,
                    allow_409=True,
                )
                self._apply_permissions(
                    client, full_name, {}, desired_grants
                )
                return desired

            patch_body: dict[str, Any] = {}
            if desired.get("owner") != current.get("owner"):
                patch_body["owner"] = desired.get("owner")
            if desired.get("properties") != current.get("properties"):
                patch_body["properties"] = desired.get("properties") or {}
            if patch_body:
                self._send(
                    client,
                    "PATCH",
                    f"/tables/{full_name}",
                    json_body=patch_body,
                )
            self._apply_permissions(
                client,
                full_name,
                current.get("grants") or {},
                desired_grants,
            )
        return desired
