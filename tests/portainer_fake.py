"""Stateful fake for the Portainer/Docker container API used by component tests."""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import unquote

import httpx


class FakePortainer:
    def __init__(
        self,
        *,
        username: str = "admin",
        password: str = "secret-portainer-password",
        images: set[str] | None = None,
    ) -> None:
        self.username = username
        self.password = password
        self.images = images or {"alpine:3.20", "data-platform/apps:latest"}
        self.containers: dict[str, dict[str, Any]] = {}
        self.requests: list[dict[str, Any]] = []
        self.writes = 0
        self.down = False
        self.reject_auth = False
        self._seq = 0

    def _response(
        self, request: httpx.Request, status: int, payload: Any = None
    ) -> httpx.Response:
        if status == 204:
            return httpx.Response(204, request=request)
        return httpx.Response(status, json=payload, request=request)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body: Any = None
        if request.content and "application/json" in request.headers.get(
            "content-type", ""
        ):
            try:
                body = json.loads(request.content.decode("utf-8"))
            except ValueError:
                body = None
        self.requests.append(
            {
                "method": method,
                "path": path,
                "query": dict(request.url.params),
                "headers": dict(request.headers),
                "body": body,
            }
        )
        if self.down:
            return self._response(request, 503, {"message": "portainer unavailable"})
        if method == "POST" and path == "/api/auth":
            if self.reject_auth or body != {
                "Username": self.username,
                "Password": self.password,
            }:
                return self._response(request, 401, {"message": "invalid credentials"})
            return self._response(request, 200, {"jwt": "portainer-test-jwt"})
        if self.reject_auth:
            return self._response(request, 401, {"message": "unauthorized"})
        if request.headers.get("authorization") != "Bearer portainer-test-jwt":
            return self._response(request, 401, {"message": "unauthorized"})
        if method == "GET" and path == "/api/endpoints":
            return self._response(request, 200, [{"Id": 1, "Name": "local", "Status": 1}])
        prefix = "/api/endpoints/1/docker"
        if method == "GET" and path == f"{prefix}/containers/json":
            filters = {}
            raw = request.url.params.get("filters")
            if raw:
                try:
                    filters = json.loads(raw)
                except ValueError:
                    filters = {}
            wanted_labels = filters.get("label") or []
            summaries = []
            for cid, container in self.containers.items():
                labels = container["labels"]
                if all(
                    label in {f"{k}={v}" for k, v in labels.items()}
                    for label in wanted_labels
                ):
                    summaries.append(
                        {
                            "Id": cid,
                            "Names": [f"/{container['name']}"],
                            "Labels": dict(labels),
                            "State": "running" if container["running"] else "created",
                        }
                    )
            return self._response(request, 200, summaries)
        match = re.match(rf"^{prefix}/containers/([^/]+)/json$", path)
        if method == "GET" and match:
            container = self.containers.get(match.group(1))
            if container is None:
                return self._response(request, 404, {"message": "not found"})
            return self._response(
                request,
                200,
                {
                    "Id": container["id"],
                    "Name": f"/{container['name']}",
                    "Config": {
                        "Image": container["image"],
                        "Cmd": list(container["cmd"]),
                        "Labels": dict(container["labels"]),
                    },
                    "State": {"Running": container["running"]},
                },
            )
        if method == "POST" and path == f"{prefix}/containers/create":
            name = unquote(request.url.params.get("name", ""))
            if not name:
                return self._response(request, 400, {"message": "missing name"})
            if any(c["name"] == name for c in self.containers.values()):
                return self._response(request, 409, {"message": "name exists"})
            image = (body or {}).get("Image")
            if image not in self.images:
                return self._response(
                    request, 404, {"message": f"No such image: {image}"}
                )
            self._seq += 1
            cid = f"container-{self._seq}"
            self.containers[cid] = {
                "id": cid,
                "name": name,
                "image": image,
                "cmd": list((body or {}).get("Cmd") or []),
                "labels": dict((body or {}).get("Labels") or {}),
                "running": False,
            }
            self.writes += 1
            return self._response(request, 201, {"Id": cid})
        match = re.match(rf"^{prefix}/containers/([^/]+)/start$", path)
        if method == "POST" and match:
            container = self.containers.get(match.group(1))
            if container is None:
                return self._response(request, 404, {"message": "not found"})
            container["running"] = True
            self.writes += 1
            return self._response(request, 204)
        match = re.match(rf"^{prefix}/containers/([^/]+)$", path)
        if method == "DELETE" and match:
            cid = match.group(1)
            if cid not in self.containers:
                return self._response(request, 404, {"message": "not found"})
            if self.containers[cid]["running"] and request.url.params.get("force") != "true":
                return self._response(request, 409, {"message": "running"})
            del self.containers[cid]
            self.writes += 1
            return self._response(request, 204)
        return self._response(
            request, 404, {"message": f"unhandled {method} {path}"}
        )
