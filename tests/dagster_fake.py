"""Minimal Dagster GraphQL fake for pipeline adapter tests."""
from __future__ import annotations

import json
from typing import Any

import httpx


class FakeDagster:
    def __init__(self, jobs: list[str] | None = None) -> None:
        self.jobs = jobs if jobs is not None else ["reconcile_job", "daily_platform"]
        self.requests: list[dict[str, Any]] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        self.requests.append(
            {"path": request.url.path, "query": body.get("query"), "variables": body.get("variables")}
        )
        if self.down:
            return httpx.Response(503, json={"errors": [{"message": "down"}]}, request=request)
        return httpx.Response(
            200,
            json={
                "data": {
                    "repositoriesOrError": {
                        "nodes": [
                            {
                                "name": "__repository__",
                                "jobs": [{"name": name} for name in self.jobs],
                            }
                        ]
                    }
                }
            },
            request=request,
        )
