"""Stateful fake for the Metabase HTTP API used by report adapter tests."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx


class FakeMetabase:
    def __init__(self) -> None:
        self.cards: dict[int, dict[str, Any]] = {}
        self.databases = [
            {"id": 2, "name": "Cube semantic layer"},
            {"id": 1, "name": "Sample Database"},
        ]
        self.requests: list[dict[str, Any]] = []
        self.writes = 0
        self.down = False
        self.reject_auth = False
        self.session_id = "mb-session-1"
        self._card_seq = 0

    def _response(
        self, request: httpx.Request, status: int, payload: Any = None
    ) -> httpx.Response:
        if status == 204:
            return httpx.Response(204, request=request)
        return httpx.Response(status, json=payload, request=request)

    @staticmethod
    def _normalize_query(dataset_query: Any) -> Any:
        if not isinstance(dataset_query, dict):
            return dataset_query
        native = dataset_query.get("native")
        if isinstance(native, dict) and "query" in native:
            return {
                "database": dataset_query.get("database"),
                "lib/type": "mbql/query",
                "stages": [
                    {
                        "lib/type": "mbql.stage/native",
                        "native": native.get("query"),
                    }
                ],
            }
        return dataset_query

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
            return self._response(request, 503, {"message": "metabase unavailable"})
        if method == "POST" and path == "/api/session":
            if self.reject_auth:
                return self._response(request, 401, {"message": "invalid credentials"})
            username = (body or {}).get("username")
            password = (body or {}).get("password")
            if not username or not password:
                return self._response(request, 400, {"message": "missing credentials"})
            return self._response(request, 200, {"id": self.session_id})
        if self.reject_auth:
            return self._response(request, 401, {"message": "unauthorized"})
        if request.headers.get("x-metabase-session") != self.session_id:
            return self._response(request, 401, {"message": "unauthorized"})
        if method == "GET" and path == "/api/database":
            return self._response(request, 200, {"data": list(self.databases)})
        if method == "GET" and path == "/api/card":
            return self._response(
                request,
                200,
                [dict(card) for card in self.cards.values() if not card.get("archived")],
            )
        if method == "POST" and path == "/api/card":
            self._card_seq += 1
            card_id = self._card_seq
            card = {
                "id": card_id,
                "archived": False,
                "visualization_settings": {},
                **dict(body or {}),
            }
            card["dataset_query"] = self._normalize_query(card.get("dataset_query"))
            self.cards[card_id] = card
            self.writes += 1
            return self._response(request, 200, dict(card))
        match = re.match(r"^/api/card/(\d+)$", path)
        if match:
            card_id = int(match.group(1))
            card = self.cards.get(card_id)
            if card is None:
                return self._response(request, 404, {"message": "not found"})
            if method == "GET":
                return self._response(request, 200, dict(card))
            if method == "PUT":
                card.update(dict(body or {}))
                card["dataset_query"] = self._normalize_query(
                    card.get("dataset_query")
                )
                self.writes += 1
                return self._response(request, 200, dict(card))
            if method == "DELETE":
                del self.cards[card_id]
                self.writes += 1
                return self._response(request, 204)
        return self._response(
            request, 404, {"message": f"unhandled {method} {path}"}
        )
