"""Shared Supabase Storage REST client and bucket/object convergence base."""
from __future__ import annotations

import json
from typing import Any, Mapping

import httpx

from ....core.errors import DomainError, ServiceUnavailableError, ValidationError
from ..planner import canonical_state


class SupabaseStorageClient:
    def __init__(
        self,
        *,
        base_url: str,
        service_role_key: str,
        anon_key: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not base_url:
            raise ValueError("Supabase URL is required")
        if not service_role_key:
            raise ValueError("Supabase service role key is required")
        self.base_url = base_url.rstrip("/")
        self.service_role_key = service_role_key
        self.anon_key = anon_key or service_role_key
        self.transport = transport
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        allow_404: bool = False,
        allow_409: bool = False,
    ) -> httpx.Response | None:
        request_headers = {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.anon_key,
            "Accept": "application/json",
            **dict(headers or {}),
        }
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.request(
                    method,
                    f"{self.base_url}{path}",
                    json=json_body,
                    content=content,
                    headers=request_headers,
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "storage adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "storage adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "storage adapter rejected credentials", code="adapter_unavailable"
            )
        if allow_404 and response.status_code in (400, 404):
            if response.status_code == 404:
                return None
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            if isinstance(payload, Mapping) and (
                payload.get("statusCode") == 404
                or payload.get("code") in ("NoSuchBucket", "NoSuchKey")
            ):
                return None
        if response.status_code == 409 and allow_409:
            return response
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                f"storage adapter returned HTTP {response.status_code}",
            )
        return response

    @staticmethod
    def _json(response: httpx.Response | None, message: str) -> Any:
        if response is None or response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise DomainError(502, "adapter_error", message) from exc

    def get_bucket(self, bucket: str) -> dict[str, Any] | None:
        response = self._request(
            "GET", f"/storage/v1/bucket/{bucket}", allow_404=True
        )
        if response is None:
            return None
        payload = self._json(
            response, "storage adapter returned invalid bucket metadata"
        )
        return payload if isinstance(payload, dict) else None

    def create_bucket(self, bucket: str, *, public: bool) -> None:
        self._request(
            "POST",
            "/storage/v1/bucket",
            json_body={"id": bucket, "name": bucket, "public": public},
            allow_409=True,
        )

    def update_bucket(self, bucket: str, *, public: bool) -> None:
        self._request(
            "PUT",
            f"/storage/v1/bucket/{bucket}",
            json_body={"public": public},
        )

    def delete_bucket(self, bucket: str) -> None:
        self._request(
            "DELETE", f"/storage/v1/bucket/{bucket}", allow_404=True
        )

    def get_object(self, bucket: str, key: str) -> Any | None:
        response = self._request(
            "GET", f"/storage/v1/object/{bucket}/{key}", allow_404=True
        )
        if response is None:
            return None
        return self._json(
            response, "storage adapter returned invalid object content"
        )

    def put_object(self, bucket: str, key: str, data: Mapping[str, Any]) -> None:
        self._request(
            "POST",
            f"/storage/v1/object/{bucket}/{key}",
            content=json.dumps(data, sort_keys=True).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-upsert": "true"},
        )

    def delete_object(self, bucket: str, key: str) -> None:
        self._request(
            "DELETE",
            f"/storage/v1/object/{bucket}/{key}",
            allow_404=True,
        )


class SupabaseBucketAdapter:
    """Shared observe/converge for bucket + governance manifest adapters."""

    adapter_name = "supabase_storage"

    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        anon_key: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.client = SupabaseStorageClient(
            base_url=supabase_url,
            service_role_key=service_role_key,
            anon_key=anon_key,
            transport=transport,
            timeout=timeout,
        )

    def desired_state(self, asset: Mapping[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def _observe_state(self, target: Mapping[str, Any]) -> dict[str, Any] | None:
        bucket = target["bucket"]
        object_target = target["object"]
        bucket_name = str(bucket["name"])
        bucket_state = self.client.get_bucket(bucket_name)
        if bucket_state is None:
            return None
        object_key = str(object_target["key"])
        content = self.client.get_object(bucket_name, object_key)
        object_state = (
            None if content is None else {"key": object_key, "content": content}
        )
        return canonical_state(
            {
                "resource": "supabase_bucket",
                "bucket": {
                    "name": bucket_name,
                    "public": bool(bucket_state.get("public")),
                },
                "object": object_state,
            }
        )

    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("storage adapter token is required")
        return self._observe_state(self.desired_state(asset))

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        observed_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("storage adapter token is required")
        if desired_state is None:
            if observed_state is None:
                return None
            bucket = observed_state.get("bucket")
            if isinstance(bucket, Mapping) and bucket.get("name"):
                bucket_name = str(bucket["name"])
                object_state = observed_state.get("object")
                if isinstance(object_state, Mapping) and object_state.get("key"):
                    self.client.delete_object(
                        bucket_name, str(object_state["key"])
                    )
                self.client.delete_bucket(bucket_name)
            return None
        live = self._observe_state(desired_state)
        target_bucket = desired_state["bucket"]
        target_object = desired_state["object"]
        bucket_name = str(target_bucket["name"])
        if live is None:
            self.client.create_bucket(
                bucket_name, public=bool(target_bucket.get("public"))
            )
        elif bool(live["bucket"].get("public")) != bool(
            target_bucket.get("public")
        ):
            self.client.update_bucket(
                bucket_name, public=bool(target_bucket.get("public"))
            )
        if target_object is None:
            live_object = live.get("object") if live else None
            if isinstance(live_object, Mapping) and live_object.get("key"):
                self.client.delete_object(
                    bucket_name, str(live_object["key"])
                )
        else:
            object_key = str(target_object["key"])
            live_object = live.get("object") if live else None
            if (
                not isinstance(live_object, Mapping)
                or live_object.get("key") != object_key
                or canonical_state(live_object.get("content"))
                != canonical_state(target_object.get("content"))
            ):
                self.client.put_object(
                    bucket_name,
                    object_key,
                    target_object["content"],
                )
        return canonical_state(desired_state)
