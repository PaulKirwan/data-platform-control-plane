"""Stateful Grafana HTTP API fake for logging sink adapter tests."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx


class FakeGrafana:
    """Minimal Grafana dashboard/folder API fake used by the logging adapter."""

    def __init__(self) -> None:
        self.folders: list[dict[str, Any]] = [
            {"id": 1, "uid": "platform-folder-uid", "title": "Platform"}
        ]
        self.dashboards: dict[str, dict[str, Any]] = {}
        self.folder_by_uid: dict[str, str] = {}
        self.requests: list[dict[str, Any]] = []
        self.writes = 0
        self.down = False
        self.reject_auth = False
        self._id_seq = 0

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
        if self.reject_auth:
            return self._response(request, 401, {"message": "unauthorized"})
        if self.down:
            return self._response(request, 503, {"message": "grafana unavailable"})
        if method == "GET" and path == "/api/folders":
            return self._response(request, 200, list(self.folders))
        if method == "GET" and path.startswith("/api/dashboards/uid/"):
            uid = path.rsplit("/", 1)[-1]
            dashboard = self.dashboards.get(uid)
            if dashboard is None:
                return self._response(request, 404, {"message": "not found"})
            return self._response(
                request,
                200,
                {
                    "dashboard": dashboard,
                    "meta": {
                        "folderTitle": self.folder_by_uid.get(uid, "General")
                    },
                },
            )
        if method == "POST" and path == "/api/dashboards/db":
            payload = body or {}
            dashboard = dict(payload.get("dashboard") or {})
            uid = str(dashboard.get("uid") or "")
            if not uid:
                return self._response(request, 400, {"message": "missing uid"})
            existing = self.dashboards.get(uid)
            if existing is not None and not payload.get("overwrite"):
                return self._response(request, 412, {"message": "exists"})
            folder_uid = payload.get("folderUid") or ""
            folder_title = "General"
            if folder_uid:
                match = next(
                    (
                        folder["title"]
                        for folder in self.folders
                        if folder["uid"] == folder_uid
                    ),
                    None,
                )
                if match is None:
                    return self._response(request, 404, {"message": "no folder"})
                folder_title = match
            self._id_seq += 1
            version = int(existing.get("version", 0)) + 1 if existing else 1
            dashboard["id"] = existing.get("id", self._id_seq) if existing else self._id_seq
            dashboard["version"] = version
            self.dashboards[uid] = dashboard
            self.folder_by_uid[uid] = folder_title
            self.writes += 1
            return self._response(
                request,
                200,
                {
                    "id": dashboard["id"],
                    "uid": uid,
                    "url": f"/d/{uid}",
                    "status": "success",
                    "version": version,
                },
            )
        if method == "DELETE" and path.startswith("/api/dashboards/uid/"):
            uid = path.rsplit("/", 1)[-1]
            if uid not in self.dashboards:
                return self._response(request, 404, {"message": "not found"})
            del self.dashboards[uid]
            self.folder_by_uid.pop(uid, None)
            self.writes += 1
            return self._response(request, 200, {"message": "Dashboard deleted"})
        return self._response(
            request, 404, {"message": f"unhandled {method} {path}"}
        )
