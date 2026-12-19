from __future__ import annotations

import json
from urllib.parse import parse_qsl, unquote

import httpx


class FakeUnityCatalog:
    """Stateful fake for Unity Catalog REST + Iceberg REST + token exchange."""

    def __init__(
        self,
        *,
        token_exchange_url: str | None = None,
        exchanged_token: str = "uc-exchanged-token",
        expected_subject_token: str | None = None,
        exchange_status: int = 200,
    ) -> None:
        self.schemas: set[tuple[str, str]] = set()
        self.tables: dict[str, dict] = {}
        self.requests: list[dict] = []
        self.down = False
        self.writes = 0
        self.token_exchange_path = (
            httpx.URL(token_exchange_url).path if token_exchange_url else None
        )
        self.exchanged_token = exchanged_token
        self.expected_subject_token = expected_subject_token
        self.exchange_status = exchange_status

    def _table_response(self, state: dict) -> dict:
        return {
            "name": state["table"],
            "catalog_name": state["catalog"],
            "schema_name": state["schema"],
            "table_type": "MANAGED",
            "data_source_format": "ICEBERG",
            "storage_location": state.get("location")
            or f"s3://lakehouse/{state['catalog']}/tables/{state['table']}",
            "owner": state.get("uc_owner"),
            "properties": state.get("properties", {}),
            "table_id": state.get("table_id", "table-uuid-1"),
        }

    def _iceberg_load(self, state: dict) -> dict:
        return {
            "metadata-location": f"s3://lakehouse/{state['catalog']}/{state['table']}/metadata.json",
            "metadata": {
                "format-version": 2,
                "table-uuid": state.get("table_id", "table-uuid-1"),
                "location": state.get("location")
                or f"s3://lakehouse/{state['catalog']}/tables/{state['table']}",
                "properties": state.get("properties", {}),
            },
            # Never return credentials in tests/logs.
            "config": {},
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        method = request.method
        body = {}
        form = {}
        if request.content and "application/json" in request.headers.get(
            "content-type", ""
        ):
            body = json.loads(request.content)
        if request.content and "application/x-www-form-urlencoded" in request.headers.get(
            "content-type", ""
        ):
            form = dict(parse_qsl(request.content.decode()))
        self.requests.append(
            {
                "method": method,
                "path": path,
                "body": body,
                "form": form,
                "authorization": request.headers.get("authorization", ""),
            }
        )
        if self.token_exchange_path and path == self.token_exchange_path:
            if self.down:
                return httpx.Response(503, json={"error": "down"}, request=request)
            if self.exchange_status >= 400:
                return httpx.Response(
                    self.exchange_status, json={"error": "exchange failed"}, request=request
                )
            if (
                self.expected_subject_token
                and form.get("subject_token") != self.expected_subject_token
            ):
                return httpx.Response(
                    401, json={"error": "bad subject"}, request=request
                )
            return httpx.Response(
                200,
                json={
                    "access_token": self.exchanged_token,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                },
                request=request,
            )
        if not request.headers.get("authorization", "").startswith("Bearer "):
            return httpx.Response(401, json={"message": "unauthenticated"}, request=request)
        if self.token_exchange_path and request.headers.get("authorization") != (
            f"Bearer {self.exchanged_token}"
        ):
            return httpx.Response(401, json={"message": "invalid token"}, request=request)
        if self.down:
            return httpx.Response(503, json={"message": "uc down"}, request=request)

        # Iceberg REST catalog endpoints --------------------------------
        if "/iceberg/v1/catalogs/" in path:
            rest = path.split("/iceberg/v1/catalogs/", 1)[1].split("/")
            catalog = rest[0]
            remainder = rest[1:]
            if remainder == ["namespaces"] and method == "POST":
                namespace = body.get("namespace") or []
                key = (catalog, ".".join(namespace))
                if key in self.schemas:
                    return httpx.Response(409, json={"message": "exists"}, request=request)
                self.schemas.add(key)
                self.writes += 1
                return httpx.Response(
                    200,
                    json={"namespace": namespace, "properties": body.get("properties", {})},
                    request=request,
                )
            if len(remainder) == 2 and remainder[0] == "namespaces" and method == "DELETE":
                schema = remainder[1]
                if not any(
                    t["catalog"] == catalog and t["schema"] == schema
                    for t in self.tables.values()
                ):
                    self.schemas.discard((catalog, schema))
                    self.writes += 1
                    return httpx.Response(204, request=request)
                return httpx.Response(409, json={"message": "not empty"}, request=request)
            if (
                len(remainder) == 3
                and remainder[0] == "namespaces"
                and remainder[2] == "tables"
                and method == "POST"
            ):
                schema = remainder[1]
                if body.get("name"):
                    table = body["name"]
                    full_name = f"{catalog}.{schema}.{table}"
                    if full_name in self.tables:
                        return httpx.Response(409, json={"message": "exists"}, request=request)
                    auth_subject = request.headers.get("authorization", "")
                    state = {
                        "catalog": catalog,
                        "schema": schema,
                        "table": table,
                        "owner": None,
                        "uc_owner": "uc-subject-from-token",
                        "location": None,
                        "properties": dict(body.get("properties", {})),
                        "grants": {},
                        "table_id": f"uuid-{table}",
                    }
                    self.tables[full_name] = state
                    self.schemas.add((catalog, schema))
                    self.writes += 1
                    return httpx.Response(200, json=self._iceberg_load(state), request=request)
                return httpx.Response(400, json={"message": "missing table name"}, request=request)
            if (
                len(remainder) == 4
                and remainder[0] == "namespaces"
                and remainder[2] == "tables"
            ):
                schema, table = remainder[1], remainder[3]
                full_name = f"{catalog}.{schema}.{table}"
                state = self.tables.get(full_name)
                if method == "GET":
                    if state is None:
                        return httpx.Response(404, json={"error": {"message": "missing"}}, request=request)
                    return httpx.Response(200, json=self._iceberg_load(state), request=request)
                if method == "POST":
                    if state is None:
                        return httpx.Response(404, json={"error": {"message": "missing"}}, request=request)
                    for requirement in body.get("requirements", []):
                        if (
                            requirement.get("type") == "assert-table-uuid"
                            and requirement.get("uuid") != state.get("table_id")
                        ):
                            return httpx.Response(409, json={"error": {"message": "uuid mismatch"}}, request=request)
                    for update in body.get("updates", []):
                        if update.get("action") == "set-properties":
                            state["properties"].update(update.get("updates", {}))
                        elif update.get("action") == "remove-properties":
                            for key in update.get("removals", []):
                                state["properties"].pop(key, None)
                    self.writes += 1
                    return httpx.Response(200, json=self._iceberg_load(state), request=request)
            return httpx.Response(404, json={"message": "unhandled iceberg"}, request=request)

        # Unity Catalog REST endpoints ----------------------------------
        if method == "GET" and path.endswith("/permissions/table/") is False and "/permissions/table/" in path:
            full_name = path.split("/permissions/table/", 1)[1]
            state = self.tables.get(full_name)
            if state is None:
                return httpx.Response(404, json={"message": "missing"}, request=request)
            return httpx.Response(
                200,
                json={
                    "privilege_assignments": [
                        {"principal": principal, "privileges": privileges}
                        for principal, privileges in sorted(state["grants"].items())
                    ]
                },
                request=request,
            )
        if method == "PATCH" and "/permissions/table/" in path:
            full_name = path.split("/permissions/table/", 1)[1]
            state = self.tables.get(full_name)
            if state is None:
                return httpx.Response(404, json={"message": "missing"}, request=request)
            for change in body.get("changes", []):
                principal = change["principal"]
                privileges = set(state["grants"].get(principal, []))
                privileges.update(change.get("add", []))
                privileges.difference_update(change.get("remove", []))
                if privileges:
                    state["grants"][principal] = sorted(privileges)
                else:
                    state["grants"].pop(principal, None)
            self.writes += 1
            return httpx.Response(200, json={}, request=request)
        if "/tables/" in path:
            full_name = path.split("/tables/", 1)[1].split("/permissions/", 1)[0]
            state = self.tables.get(full_name)
            if method == "GET":
                if state is None:
                    return httpx.Response(404, json={"message": "missing"}, request=request)
                return httpx.Response(200, json=self._table_response(state), request=request)
            if method == "DELETE":
                if state is None:
                    return httpx.Response(404, json={"message": "missing"}, request=request)
                self.tables.pop(full_name, None)
                self.writes += 1
                return httpx.Response(204, request=request)
        return httpx.Response(404, json={"message": "unhandled"}, request=request)
