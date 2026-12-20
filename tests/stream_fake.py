"""Stateful fakes for Kafka admin and Apicurio Registry stream adapter tests."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx


class FakeKafkaAdmin:
    """In-memory Kafka topic admin boundary used by the stream adapter."""

    def __init__(self) -> None:
        self.topics: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self.writes = 0
        self.down = False

    def _check_down(self) -> None:
        if self.down:
            raise RuntimeError("kafka broker unavailable")

    def observe_topic(self, topic: str) -> dict[str, Any] | None:
        self.calls.append({"method": "observe_topic", "topic": topic})
        self._check_down()
        state = self.topics.get(topic)
        if state is None:
            return None
        return {
            "partitions": state["partitions"],
            "retentionMs": state["retentionMs"],
            "cleanupPolicy": state["cleanupPolicy"],
        }

    def create_topic(
        self,
        topic: str,
        *,
        partitions: int,
        retention_ms: int,
        cleanup_policy: str,
    ) -> None:
        self.calls.append(
            {
                "method": "create_topic",
                "topic": topic,
                "partitions": partitions,
                "retentionMs": retention_ms,
                "cleanupPolicy": cleanup_policy,
            }
        )
        self._check_down()
        if topic in self.topics:
            raise RuntimeError("topic already exists")
        self.topics[topic] = {
            "partitions": partitions,
            "retentionMs": retention_ms,
            "cleanupPolicy": cleanup_policy,
        }
        self.writes += 1

    def update_topic(
        self,
        topic: str,
        *,
        partitions: int,
        retention_ms: int,
        cleanup_policy: str,
    ) -> None:
        self.calls.append(
            {
                "method": "update_topic",
                "topic": topic,
                "partitions": partitions,
                "retentionMs": retention_ms,
                "cleanupPolicy": cleanup_policy,
            }
        )
        self._check_down()
        state = self.topics.get(topic)
        if state is None:
            raise RuntimeError("topic does not exist")
        if partitions < state["partitions"]:
            raise ValueError("cannot shrink partitions")
        state.update(
            {
                "partitions": partitions,
                "retentionMs": retention_ms,
                "cleanupPolicy": cleanup_policy,
            }
        )
        self.writes += 1

    def delete_topic(self, topic: str) -> None:
        self.calls.append({"method": "delete_topic", "topic": topic})
        self._check_down()
        if topic in self.topics:
            del self.topics[topic]
            self.writes += 1


class FakeApicurioRegistry:
    """Stateful fake for Apicurio Registry v2 artifact REST endpoints."""

    def __init__(self) -> None:
        self.artifacts: dict[str, dict[str, Any]] = {}
        self.requests: list[dict[str, Any]] = []
        self.writes = 0
        self.down = False

    def _response(
        self, request: httpx.Request, status: int, payload: Any = None
    ) -> httpx.Response:
        if status == 204:
            return httpx.Response(204, request=request)
        return httpx.Response(status, json=payload, request=request)

    def _meta(self, artifact: dict[str, Any]) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "id": artifact["id"],
            "type": "JSON",
            "version": str(artifact["version"]),
            "state": "ENABLED",
        }
        for key in ("name", "description", "labels"):
            if artifact.get(key) is not None:
                meta[key] = artifact[key]
        return meta

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body_json: Any = None
        if request.content and "application/json" in request.headers.get(
            "content-type", ""
        ):
            try:
                body_json = json.loads(request.content.decode("utf-8"))
            except ValueError:
                body_json = None
        self.requests.append(
            {
                "method": method,
                "path": path,
                "headers": dict(request.headers),
                "body": body_json,
                "content": request.content.decode("utf-8")
                if method in ("POST", "PUT")
                and not path.endswith("/meta")
                and "/rules" not in path
                else None,
            }
        )
        if self.down:
            return self._response(
                request, 503, {"message": "registry unavailable"}
            )
        prefix = "/apis/registry/v2/groups/default/artifacts"
        if not path.startswith(prefix):
            return self._response(request, 404, {"message": "not found"})
        remainder = path[len(prefix) :]
        if method == "POST" and remainder in ("", "/"):
            artifact_id = request.headers.get("x-registry-artifactid", "")
            if not artifact_id:
                return self._response(request, 400, {"message": "missing id"})
            if artifact_id in self.artifacts:
                return self._response(
                    request, 409, {"message": "artifact exists"}
                )
            content = json.loads(request.content.decode("utf-8"))
            self.artifacts[artifact_id] = {
                "id": artifact_id,
                "content": content,
                "version": 1,
                "rules": {},
                "name": None,
                "description": None,
                "labels": None,
            }
            self.writes += 1
            return self._response(
                request, 200, self._meta(self.artifacts[artifact_id])
            )
        match = re.match(r"^/([^/]+)(.*)$", remainder)
        if not match:
            return self._response(request, 404, {"message": "not found"})
        artifact_id, suffix = match.group(1), match.group(2)
        artifact = self.artifacts.get(artifact_id)
        if artifact is None:
            return self._response(request, 404, {"message": "missing artifact"})
        if suffix == "/meta" and method == "GET":
            return self._response(request, 200, self._meta(artifact))
        if suffix == "/meta" and method == "PUT":
            body = body_json or {}
            artifact["name"] = body.get("name")
            artifact["description"] = body.get("description")
            artifact["labels"] = list(body.get("labels") or [])
            self.writes += 1
            return self._response(request, 204)
        if suffix == "" and method == "GET":
            return self._response(request, 200, artifact["content"])
        if suffix == "" and method == "PUT":
            artifact["content"] = json.loads(request.content.decode("utf-8"))
            artifact["version"] += 1
            self.writes += 1
            return self._response(request, 200, self._meta(artifact))
        if suffix == "" and method == "DELETE":
            del self.artifacts[artifact_id]
            self.writes += 1
            return self._response(request, 204)
        if suffix == "/rules/COMPATIBILITY":
            if method == "GET":
                rule = artifact["rules"].get("COMPATIBILITY")
                if rule is None:
                    return self._response(request, 404, {"message": "no rule"})
                return self._response(
                    request,
                    200,
                    {"type": "COMPATIBILITY", "config": rule},
                )
            if method == "PUT":
                if "COMPATIBILITY" not in artifact["rules"]:
                    return self._response(request, 404, {"message": "no rule"})
                artifact["rules"]["COMPATIBILITY"] = (body_json or {}).get(
                    "config"
                )
                self.writes += 1
                return self._response(
                    request,
                    200,
                    {
                        "type": "COMPATIBILITY",
                        "config": artifact["rules"]["COMPATIBILITY"],
                    },
                )
        if suffix == "/rules" and method == "POST":
            body = body_json or {}
            rule_type = body.get("type", "")
            if rule_type in artifact["rules"]:
                return self._response(request, 409, {"message": "rule exists"})
            artifact["rules"][rule_type] = body.get("config")
            self.writes += 1
            return self._response(request, 204)
        return self._response(
            request, 404, {"message": f"unhandled {method} {path}"}
        )
