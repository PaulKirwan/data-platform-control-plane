from __future__ import annotations

import json
from urllib.parse import unquote

import httpx


class FakeUnityCatalog:
    def __init__(self) -> None:
        self.schemas: set[tuple[str, str]] = set()
        self.tables: dict[str, dict] = {}
        self.requests: list[dict] = []
        self.down = False
        self.writes = 0

    def _table_response(self, state: dict) -> dict:
        return {
            "name": state["table"],
            "catalog_name": state["catalog"],
            "schema_name": state["schema"],
            "table_type": "EXTERNAL" if state.get("location") else "MANAGED",
            "storage_location": state.get("location"),
            "owner": state.get("owner"),
            "properties": state.get("properties", {}),
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        method = request.method
        body = {}
        if request.content and "application/json" in request.headers.get(
            "content-type", ""
        ):
            body = json.loads(request.content)
        self.requests.append({"method": method, "path": path, "body": body})
        assert request.headers.get("authorization", "").startswith("Bearer ")
        if self.down:
            return httpx.Response(503, json={"message": "uc down"}, request=request)
        if method == "POST" and path.endswith("/schemas"):
            key = (body["catalog_name"], body["name"])
            if key in self.schemas:
                return httpx.Response(409, json={"message": "exists"}, request=request)
            self.schemas.add(key)
            self.writes += 1
            return httpx.Response(201, json={"name": body["name"]}, request=request)
        if method == "POST" and path.endswith("/tables"):
            full_name = f"{body['catalog_name']}.{body['schema_name']}.{body['name']}"
            if full_name in self.tables:
                return httpx.Response(409, json={"message": "exists"}, request=request)
            state = {
                "catalog": body["catalog_name"],
                "schema": body["schema_name"],
                "table": body["name"],
                "owner": body.get("owner"),
                "location": body.get("storage_location"),
                "properties": body.get("properties", {}),
                "grants": {},
            }
            self.tables[full_name] = state
            self.writes += 1
            return httpx.Response(
                200, json=self._table_response(state), request=request
            )
        if method == "PATCH" and "/permissions/table/" in path:
            full_name = path.split("/permissions/table/", 1)[1].split("/permissions/", 1)[0]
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
        if method == "GET" and "/permissions/table/" in path:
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
        if "/tables/" in path:
            full_name = path.split("/tables/", 1)[1].split("/permissions/", 1)[0]
            state = self.tables.get(full_name)
            if method == "GET":
                if state is None:
                    return httpx.Response(404, json={"message": "missing"}, request=request)
                return httpx.Response(
                    200, json=self._table_response(state), request=request
                )
            if method == "PATCH":
                if state is None:
                    return httpx.Response(404, json={"message": "missing"}, request=request)
                if "owner" in body:
                    state["owner"] = body["owner"]
                if "properties" in body:
                    state["properties"] = body["properties"]
                self.writes += 1
                return httpx.Response(
                    200, json=self._table_response(state), request=request
                )
            if method == "DELETE":
                if state is None:
                    return httpx.Response(404, json={"message": "missing"}, request=request)
                self.tables.pop(full_name, None)
                self.writes += 1
                return httpx.Response(204, request=request)
        return httpx.Response(404, json={"message": "unhandled"}, request=request)
