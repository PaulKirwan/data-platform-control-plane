"""Stateful fake for Supabase Storage REST API used by remaining adapter tests."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx


class FakeSupabaseStorage:
    def __init__(self, expected_key: str = "test-service-key") -> None:
        self.expected_key = expected_key
        self.buckets: dict[str, dict[str, Any]] = {}
        self.requests: list[dict[str, Any]] = []
        self.writes = 0
        self.down = False
        self.reject_auth = False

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
                "headers": dict(request.headers),
                "body": body,
            }
        )
        if self.down:
            return self._response(request, 503, {"message": "storage unavailable"})
        if self.reject_auth:
            return self._response(request, 401, {"message": "unauthorized"})
        if request.headers.get("authorization") != f"Bearer {self.expected_key}":
            return self._response(request, 401, {"message": "invalid key"})
        if method == "GET" and path == "/storage/v1/bucket":
            return self._response(
                request, 200, [{"id": k, "name": k, **v} for k, v in self.buckets.items()]
            )
        if method == "POST" and path == "/storage/v1/bucket":
            bucket_id = str((body or {}).get("id") or (body or {}).get("name") or "")
            if not bucket_id:
                return self._response(request, 400, {"message": "missing bucket"})
            if bucket_id in self.buckets:
                return self._response(request, 409, {"message": "exists"})
            self.buckets[bucket_id] = {
                "public": bool((body or {}).get("public", False)),
                "objects": {},
            }
            self.writes += 1
            return self._response(request, 200, {"name": bucket_id})
        match = re.match(r"^/storage/v1/bucket/([^/]+)$", path)
        if match:
            bucket_id = match.group(1)
            bucket = self.buckets.get(bucket_id)
            if bucket is None:
                return self._response(
                    request, 400, {"statusCode": 404, "message": "Bucket not found"}
                )
            if method == "GET":
                return self._response(
                    request,
                    200,
                    {"id": bucket_id, "name": bucket_id, "public": bucket["public"]},
                )
            if method == "PUT":
                if "public" in (body or {}):
                    bucket["public"] = bool(body["public"])
                self.writes += 1
                return self._response(request, 200, {"message": "updated"})
            if method == "DELETE":
                if bucket["objects"]:
                    return self._response(request, 400, {"message": "not empty"})
                del self.buckets[bucket_id]
                self.writes += 1
                return self._response(request, 200, {"message": "deleted"})
        match = re.match(r"^/storage/v1/object/([^/]+)/(.+)$", path)
        if match:
            bucket_id, object_key = match.group(1), match.group(2)
            bucket = self.buckets.get(bucket_id)
            if bucket is None:
                return self._response(
                    request, 400, {"statusCode": 404, "message": "Bucket not found"}
                )
            objects = bucket["objects"]
            if method == "GET":
                if object_key not in objects:
                    return self._response(
                        request, 400, {"statusCode": 404, "message": "Object not found"}
                    )
                return self._response(request, 200, objects[object_key])
            if method == "POST":
                if object_key in objects and request.headers.get("x-upsert") != "true":
                    return self._response(request, 409, {"message": "exists"})
                objects[object_key] = body
                self.writes += 1
                return self._response(request, 200, {"Key": f"{bucket_id}/{object_key}"})
            if method == "DELETE":
                if object_key not in objects:
                    return self._response(
                        request, 400, {"statusCode": 404, "message": "Object not found"}
                    )
                del objects[object_key]
                self.writes += 1
                return self._response(request, 200, {"message": "deleted"})
        return self._response(
            request, 404, {"message": f"unhandled {method} {path}"}
        )
