# @arch-rel: REL-DEPLOYER-DEPLOYER-03
"""Unity Catalog / Iceberg REST database adapter.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-DBADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-01, REL-DEPLOYER-DEPLOYER-03

Observes and converges governed Iceberg tables through Unity Catalog and its
Iceberg REST Catalog surface as the product service principal. When a token
exchange URL is configured (the platform's Dex-to-UC exchange) the product
service-principal token is exchanged for a UC-issued access token before any
catalog call. Namespaces and tables are created/updated through Iceberg REST,
metadata and grants are read/patched through Unity Catalog REST, logical owners
and grant principals are normalized/mapped for idempotency, and rollback drops
tables created by an apply (with best-effort cleanup of an empty namespace).
Tokens are passed per call and never included in errors or logs, and credential
responses from Iceberg REST are never returned/logged.
"""
from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import quote

import httpx

from ....core.errors import DomainError, ServiceUnavailableError, ValidationError
from ..planner import canonical_state

SERVER_MANAGED_PROPERTIES = frozenset({"write.parquet.compression-codec"})
DEFAULT_TABLE_SCHEMA = {
    "type": "struct",
    "schema-id": 0,
    "fields": [
        {
            "id": 1,
            "name": "id",
            "required": False,
            "type": "long",
        }
    ],
}


class UnityCatalogAdapter:
    def __init__(
        self,
        *,
        base_url: str,
        iceberg_url: str | None = None,
        token_exchange_url: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not base_url:
            raise ValueError("Unity Catalog base URL is required")
        self.base_url = base_url.rstrip("/")
        self.iceberg_url = (
            iceberg_url.rstrip("/")
            if iceberg_url
            else f"{self.base_url}/iceberg"
        )
        self.token_exchange_url = token_exchange_url
        self.transport = transport
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Tokens / HTTP helpers
    # ------------------------------------------------------------------
    def _exchange_token(self, token: str) -> str:
        if not token:
            raise ValidationError("database adapter token is required")
        if not self.token_exchange_url:
            return token
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.post(
                    self.token_exchange_url,
                    data={
                        "grant_type": (
                            "urn:ietf:params:oauth:grant-type:token-exchange"
                        ),
                        "subject_token": token,
                        "subject_token_type": (
                            "urn:ietf:params:oauth:token-type:jwt"
                        ),
                        "requested_token_type": (
                            "urn:ietf:params:oauth:token-type:access_token"
                        ),
                    },
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "database adapter token exchange unavailable",
                code="adapter_unavailable",
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "database adapter token exchange unavailable",
                code="adapter_unavailable",
            )
        if response.status_code >= 400:
            raise ServiceUnavailableError(
                "database adapter rejected service-principal credentials",
                code="adapter_unavailable",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise DomainError(
                502,
                "adapter_error",
                "database adapter returned invalid token exchange response",
            ) from exc
        access_token = (
            payload.get("access_token")
            if isinstance(payload, Mapping)
            else None
        )
        if not isinstance(access_token, str) or not access_token:
            raise DomainError(
                502,
                "adapter_error",
                "database adapter returned no exchanged access token",
            )
        return access_token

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

    def _iceberg_client(self, token: str) -> httpx.Client:
        if not token:
            raise ValidationError("database adapter token is required")
        return httpx.Client(
            base_url=self.iceberg_url,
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

    @staticmethod
    def _namespace_body(schema: str) -> str:
        return quote(schema, safe="")

    def _observe_grants(
        self,
        client: httpx.Client,
        full_name: str,
        principal_aliases: Mapping[str, str] | None,
    ) -> dict[str, list[str]]:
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
        reverse_aliases = {
            str(actual): str(logical)
            for logical, actual in (principal_aliases or {}).items()
        }
        grants: dict[str, list[str]] = {}
        for assignment in assignments:
            if not isinstance(assignment, Mapping):
                continue
            principal = assignment.get("principal")
            privileges = assignment.get("privileges")
            if isinstance(principal, str) and isinstance(privileges, list):
                logical = reverse_aliases.get(principal, principal)
                grants[logical] = sorted(str(item) for item in privileges)
        return grants

    @staticmethod
    def _alias_grants(
        grants: Mapping[str, Any],
        principal_aliases: Mapping[str, str] | None,
    ) -> dict[str, list[str]]:
        aliases = principal_aliases or {}
        mapped: dict[str, list[str]] = {}
        for principal, privileges in grants.items():
            actual = aliases.get(str(principal), str(principal))
            existing = set(mapped.get(actual, []))
            existing.update(str(item) for item in privileges)
            mapped[actual] = sorted(existing)
        return mapped

    @staticmethod
    def _normalize_properties(properties: Mapping[str, Any]) -> dict[str, Any]:
        return {
            str(key): value
            for key, value in properties.items()
            if str(key) not in SERVER_MANAGED_PROPERTIES
        }

    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,
    ) -> dict[str, Any] | None:
        config = asset.get("configuration") or {}
        catalog = str(config.get("catalog", ""))
        schema = str(config.get("schema", ""))
        table = str(config.get("table", ""))
        full_name = self._full_name(catalog, schema, table)
        uc_token = self._exchange_token(token)
        with self._client(uc_token) as client:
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
            raw_properties = payload.get("properties") or {}
            if not isinstance(raw_properties, dict):
                raise DomainError(
                    502,
                    "adapter_error",
                    "database adapter returned invalid table properties",
                )
            properties = self._normalize_properties(raw_properties)
            grants = self._observe_grants(client, full_name, principal_aliases)
        return canonical_state(
            {
                "catalog": catalog,
                "schema": schema,
                "table": table,
                # Unity Catalog assigns the technical owner from the
                # authenticated principal; logical product ownership is stored
                # in control_plane.owner for idempotent plan comparison.
                "owner": properties.get("control_plane.owner"),
                "location": None,
                "properties": properties,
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

    def _create_namespace_and_table(
        self,
        iceberg_token: str,
        *,
        catalog: str,
        schema: str,
        table: str,
        properties: Mapping[str, Any],
    ) -> None:
        with self._iceberg_client(iceberg_token) as iceberg:
            self._send(
                iceberg,
                "POST",
                f"/v1/catalogs/{catalog}/namespaces",
                json_body={"namespace": [schema]},
                allow_409=True,
            )
            self._send(
                iceberg,
                "POST",
                f"/v1/catalogs/{catalog}/namespaces/{self._namespace_body(schema)}/tables",
                json_body={
                    "name": table,
                    "schema": DEFAULT_TABLE_SCHEMA,
                    "properties": dict(properties),
                },
                allow_409=True,
            )

    def _update_table_properties(
        self,
        iceberg_token: str,
        *,
        catalog: str,
        schema: str,
        table: str,
        desired_properties: Mapping[str, Any],
    ) -> None:
        with self._iceberg_client(iceberg_token) as iceberg:
            load = self._send(
                iceberg,
                "GET",
                f"/v1/catalogs/{catalog}/namespaces/{self._namespace_body(schema)}/tables/{quote(table, safe='')}",
            )
            payload = self._payload(load)
            metadata = (
                payload.get("metadata")
                if isinstance(payload, Mapping)
                else None
            )
            if not isinstance(metadata, Mapping):
                raise DomainError(
                    502,
                    "adapter_error",
                    "database adapter returned invalid table metadata",
                )
            table_uuid = metadata.get("table-uuid")
            if not isinstance(table_uuid, str) or not table_uuid:
                raise DomainError(
                    502,
                    "adapter_error",
                    "database adapter returned table metadata without uuid",
                )
            current_properties = metadata.get("properties") or {}
            if not isinstance(current_properties, Mapping):
                current_properties = {}
            removals = sorted(
                str(key)
                for key in current_properties
                if str(key) not in desired_properties
                and str(key) not in SERVER_MANAGED_PROPERTIES
            )
            updates: list[dict[str, Any]] = [
                {
                    "action": "set-properties",
                    "updates": dict(desired_properties),
                }
            ]
            if removals:
                updates.append(
                    {
                        "action": "remove-properties",
                        "removals": removals,
                    }
                )
            self._send(
                iceberg,
                "POST",
                f"/v1/catalogs/{catalog}/namespaces/{self._namespace_body(schema)}/tables/{quote(table, safe='')}",
                json_body={
                    "identifier": {
                        "namespace": [schema],
                        "name": table,
                    },
                    "requirements": [
                        {
                            "type": "assert-table-uuid",
                            "uuid": table_uuid,
                        }
                    ],
                    "updates": updates,
                },
            )

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        current_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,
    ) -> dict[str, Any] | None:
        uc_token = self._exchange_token(token)
        if desired_state is None:
            if current_state is None:
                return None
            catalog = str(current_state.get("catalog", ""))
            schema = str(current_state.get("schema", ""))
            table = str(current_state.get("table", ""))
            full_name = self._full_name(catalog, schema, table)
            with self._client(uc_token) as client:
                self._send(
                    client,
                    "DELETE",
                    f"/tables/{full_name}",
                    allow_404=True,
                )
            # Best-effort removal of the now-empty schema/namespace; existing
            # non-empty or pre-existing schemas are left untouched.
            try:
                with self._iceberg_client(uc_token) as iceberg:
                    iceberg.request(
                        "DELETE",
                        f"/v1/catalogs/{catalog}/namespaces/{self._namespace_body(schema)}",
                    )
            except httpx.HTTPError:
                pass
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
        desired_properties = dict(desired.get("properties") or {})
        desired_grants_uc = self._alias_grants(
            desired.get("grants") or {}, principal_aliases
        )
        with self._client(uc_token) as client:
            if current is None:
                self._create_namespace_and_table(
                    uc_token,
                    catalog=catalog,
                    schema=schema,
                    table=table,
                    properties=desired_properties,
                )
                self._apply_permissions(
                    client, full_name, {}, desired_grants_uc
                )
                return desired
            properties_changed = (
                (current.get("owner") != desired.get("owner"))
                or (
                    self._normalize_properties(current.get("properties") or {})
                    != self._normalize_properties(desired_properties)
                )
            )
            if properties_changed:
                self._update_table_properties(
                    uc_token,
                    catalog=catalog,
                    schema=schema,
                    table=table,
                    desired_properties=desired_properties,
                )
            current_grants_uc = self._alias_grants(
                current.get("grants") or {}, principal_aliases
            )
            self._apply_permissions(
                client, full_name, current_grants_uc, desired_grants_uc
            )
        return desired
