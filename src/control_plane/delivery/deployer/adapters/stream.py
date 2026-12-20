# @arch-rel: REL-DEPLOYER-DATAPLATFORM-03
# @arch-rel: REL-DEPLOYER-DEPLOYER-04
"""Kafka topic and Apicurio Registry stream asset adapter.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-STREAMADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-03, REL-DEPLOYER-DEPLOYER-04

Observes and converges governed Kafka topics (partitions, retention.ms,
cleanup.policy) and Apicurio Registry JSON schemas (artifact content,
COMPATIBILITY rule, governance metadata labels) as the product service
principal. Failures fail closed with redacted errors; partition shrinkage is
rejected; rollback restores prior observed state or removes resources created
by the apply. Tokens are never logged or included in error details.
"""
from __future__ import annotations

import time
from typing import Any, Mapping

import httpx

from ....core.errors import (
    DomainError,
    ServiceUnavailableError,
    ValidationError,
)
from ..planner import canonical_state, desired_stream_state, parse_retention_ms

__all__ = [
    "KafkaApicurioAdapter",
    "KafkaPythonAdmin",
    "parse_retention_ms",
]

_API_PREFIX = "/apis/registry/v2/groups/default/artifacts"


class KafkaPythonAdmin:
    """Thin Kafka admin boundary over kafka-python's KafkaAdminClient."""

    def __init__(self, bootstrap_servers: str, *, timeout: float = 10.0) -> None:
        if not bootstrap_servers:
            raise ValueError("Kafka bootstrap servers are required")
        self.bootstrap_servers = bootstrap_servers
        self.timeout = timeout

    def _client(self) -> Any:
        try:
            from kafka.admin import KafkaAdminClient
        except ImportError as exc:  # pragma: no cover - dependency is packaged
            raise ServiceUnavailableError(
                "stream adapter unavailable", code="adapter_unavailable"
            ) from exc
        timeout_ms = max(1000, int(self.timeout * 1000))
        return KafkaAdminClient(
            bootstrap_servers=self.bootstrap_servers,
            request_timeout_ms=timeout_ms,
            bootstrap_timeout_ms=timeout_ms,
            client_id="control-plane-deployer",
        )

    @staticmethod
    def _config_map(configs: Any, topic: str) -> dict[str, Any]:
        if not isinstance(configs, Mapping):
            return {}
        container = configs.get("topic")
        if not isinstance(container, Mapping):
            container = next(
                (value for value in configs.values() if isinstance(value, Mapping)),
                {},
            )
        inner = container.get(topic, {})
        return inner if isinstance(inner, Mapping) else {}

    def observe_topic(self, topic: str) -> dict[str, Any] | None:
        from kafka.admin import ConfigResource, ConfigResourceType

        client = self._client()
        try:
            if topic not in client.list_topics():
                return None
            described = client.describe_topics([topic])
            if not described:
                return None
            partitions = len(described[0].get("partitions") or [])
            resource = ConfigResource(ConfigResourceType.TOPIC, topic)
            configs = client.describe_configs([resource], config_filter="all")
            inner = self._config_map(configs, topic)

            def value(name: str) -> Any:
                entry = inner.get(name)
                if isinstance(entry, Mapping):
                    return entry.get("value")
                return getattr(entry, "value", None)

            return {
                "partitions": partitions,
                "retentionMs": int(value("retention.ms") or 0),
                "cleanupPolicy": str(value("cleanup.policy") or "delete"),
            }
        finally:
            client.close()

    def _wait_topic(self, topic: str, *, present: bool) -> None:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            client = self._client()
            try:
                exists = topic in client.list_topics()
            finally:
                client.close()
            if exists is present:
                return
            time.sleep(0.2)

    def create_topic(
        self,
        topic: str,
        *,
        partitions: int,
        retention_ms: int,
        cleanup_policy: str,
    ) -> None:
        from kafka.admin import NewTopic

        timeout_ms = max(1000, int(self.timeout * 1000))
        client = self._client()
        try:
            client.create_topics(
                [
                    NewTopic(
                        name=topic,
                        num_partitions=partitions,
                        replication_factor=1,
                        topic_configs={
                            "retention.ms": str(retention_ms),
                            "cleanup.policy": cleanup_policy,
                        },
                    )
                ],
                timeout_ms=timeout_ms,
                wait_for_metadata=True,
            )
        finally:
            client.close()
        self._wait_topic(topic, present=True)

    def update_topic(
        self,
        topic: str,
        *,
        partitions: int,
        retention_ms: int,
        cleanup_policy: str,
    ) -> None:
        from kafka.admin import (
            ConfigResource,
            ConfigResourceType,
            NewPartitions,
        )

        timeout_ms = max(1000, int(self.timeout * 1000))
        client = self._client()
        try:
            described = client.describe_topics([topic])
            if not described:
                raise RuntimeError("topic does not exist")
            current_partitions = len(described[0].get("partitions") or [])
            if partitions < current_partitions:
                raise ValidationError(
                    f"Kafka cannot shrink topic {topic!r} partitions from "
                    f"{current_partitions} to {partitions}"
                )
            if partitions > current_partitions:
                client.create_partitions(
                    {topic: NewPartitions(partitions)},
                    timeout_ms=timeout_ms,
                    raise_errors=True,
                )
            resource = ConfigResource(
                ConfigResourceType.TOPIC,
                topic,
                configs={
                    "retention.ms": str(retention_ms),
                    "cleanup.policy": cleanup_policy,
                },
            )
            client.alter_configs([resource], raise_on_unknown=True)
        finally:
            client.close()

    def delete_topic(self, topic: str) -> None:
        timeout_ms = max(1000, int(self.timeout * 1000))
        client = self._client()
        try:
            if topic not in client.list_topics():
                return
            client.delete_topics(
                [topic], timeout_ms=timeout_ms, raise_errors=True
            )
        finally:
            client.close()
        self._wait_topic(topic, present=False)


class KafkaApicurioAdapter:
    """Stream adapter implementing the engine's observe/converge contract."""

    adapter_name = "kafka_apicurio"

    def __init__(
        self,
        *,
        kafka_bootstrap_servers: str = "",
        registry_url: str = "",
        kafka_admin: Any | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if kafka_admin is None:
            if not kafka_bootstrap_servers:
                raise ValueError("Kafka bootstrap servers are required")
            kafka_admin = KafkaPythonAdmin(
                kafka_bootstrap_servers, timeout=timeout
            )
        if not registry_url:
            raise ValueError("Apicurio registry URL is required")
        self.kafka_admin = kafka_admin
        self.registry_url = registry_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Error-mapping helpers
    # ------------------------------------------------------------------
    def _kafka_call(self, operation: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(self.kafka_admin, operation)(*args, **kwargs)
        except (DomainError, ValidationError):
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed, redacted detail
            raise ServiceUnavailableError(
                "stream adapter unavailable", code="adapter_unavailable"
            ) from exc

    def _registry_request(
        self,
        method: str,
        suffix: str,
        *,
        token: str,
        json_body: Any | None = None,
        headers: Mapping[str, str] | None = None,
        allow_404: bool = False,
        allow_409: bool = False,
    ) -> httpx.Response | None:
        if not token:
            raise ValidationError("stream adapter token is required")
        request_headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            **dict(headers or {}),
        }
        try:
            with httpx.Client(
                transport=self.transport, timeout=self.timeout
            ) as client:
                response = client.request(
                    method,
                    f"{self.registry_url}{_API_PREFIX}{suffix}",
                    json=json_body,
                    headers=request_headers,
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "stream adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "stream adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "stream adapter rejected service-principal credentials",
                code="adapter_unavailable",
            )
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code == 409 and allow_409:
            return response
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                "stream adapter registry returned HTTP "
                f"{response.status_code}",
            )
        return response

    @staticmethod
    def _json(response: httpx.Response | None, message: str) -> Any:
        if response is None or response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise DomainError(502, "adapter_error", message) from exc

    # ------------------------------------------------------------------
    # Observation
    # ------------------------------------------------------------------
    def _observe_topic(self, topic: str) -> dict[str, Any] | None:
        state = self._kafka_call("observe_topic", topic)
        if not state:
            return None
        return {
            "name": topic,
            "partitions": int(state["partitions"]),
            "retentionMs": int(state["retentionMs"]),
            "cleanupPolicy": str(state["cleanupPolicy"]),
        }

    def _observe_schema(
        self, subject: str, *, token: str
    ) -> dict[str, Any] | None:
        meta_response = self._registry_request(
            "GET", f"/{subject}/meta", token=token, allow_404=True
        )
        if meta_response is None:
            return None
        meta = self._json(meta_response, "stream adapter registry returned invalid artifact metadata")
        content_response = self._registry_request(
            "GET", f"/{subject}", token=token
        )
        content = self._json(
            content_response,
            "stream adapter registry returned invalid schema JSON",
        )
        rule_response = self._registry_request(
            "GET",
            f"/{subject}/rules/COMPATIBILITY",
            token=token,
            allow_404=True,
        )
        compatibility = None
        if rule_response is not None:
            rule = self._json(
                rule_response,
                "stream adapter registry returned invalid compatibility rule",
            )
            if isinstance(rule, Mapping):
                configured = rule.get("config")
                compatibility = (
                    str(configured) if configured is not None else None
                )
        if not isinstance(meta, Mapping):
            meta = {}
        return {
            "subject": subject,
            "type": "JSON",
            "compatibility": compatibility,
            "content": canonical_state(content),
            "name": meta.get("name"),
            "description": meta.get("description"),
            "labels": sorted(
                str(label) for label in (meta.get("labels") or [])
            ),
        }

    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("stream adapter token is required")
        desired = desired_stream_state(asset)
        topic_state = self._observe_topic(desired["topic"]["name"])
        schema_state = self._observe_schema(
            desired["schema"]["subject"], token=token
        )
        if topic_state is None and schema_state is None:
            return None
        return {"topic": topic_state, "schema": schema_state}

    # ------------------------------------------------------------------
    # Convergence
    # ------------------------------------------------------------------
    def _ensure_topic(
        self,
        topic: Mapping[str, Any],
        current: Mapping[str, Any] | None,
    ) -> None:
        name = str(topic["name"])
        if current is None:
            self._kafka_call(
                "create_topic",
                name,
                partitions=int(topic["partitions"]),
                retention_ms=int(topic["retentionMs"]),
                cleanup_policy=str(topic["cleanupPolicy"]),
            )
            return
        if int(topic["partitions"]) < int(current.get("partitions", 0)):
            raise ValidationError(
                f"Kafka cannot shrink topic {name!r} partitions from "
                f"{current.get('partitions')} to {topic['partitions']}"
            )
        changed = (
            int(topic["partitions"]) != int(current.get("partitions", 0))
            or int(topic["retentionMs"]) != int(current.get("retentionMs", 0))
            or str(topic["cleanupPolicy"])
            != str(current.get("cleanupPolicy", ""))
        )
        if changed:
            self._kafka_call(
                "update_topic",
                name,
                partitions=int(topic["partitions"]),
                retention_ms=int(topic["retentionMs"]),
                cleanup_policy=str(topic["cleanupPolicy"]),
            )

    def _ensure_schema(
        self,
        schema: Mapping[str, Any],
        current: Mapping[str, Any] | None,
        *,
        token: str,
    ) -> None:
        subject = str(schema["subject"])
        desired_content = canonical_state(schema["content"])
        if current is None:
            response = self._registry_request(
                "POST",
                "",
                token=token,
                json_body=schema["content"],
                headers={
                    "X-Registry-ArtifactId": subject,
                    "X-Registry-ArtifactType": "JSON",
                    "Content-Type": "application/json",
                },
                allow_409=True,
            )
            if response is not None and response.status_code == 409:
                self._registry_request(
                    "PUT",
                    f"/{subject}",
                    token=token,
                    json_body=schema["content"],
                    headers={"Content-Type": "application/json"},
                )
        elif canonical_state(current.get("content")) != desired_content:
            self._registry_request(
                "PUT",
                f"/{subject}",
                token=token,
                json_body=schema["content"],
                headers={"Content-Type": "application/json"},
            )
        current_meta_matches = (
            current is not None
            and current.get("name") == schema.get("name")
            and current.get("description") == schema.get("description")
            and sorted(str(item) for item in (current.get("labels") or []))
            == sorted(str(item) for item in (schema.get("labels") or []))
        )
        if not current_meta_matches:
            self._registry_request(
                "PUT",
                f"/{subject}/meta",
                token=token,
                json_body={
                    "name": schema.get("name"),
                    "description": schema.get("description"),
                    "labels": list(schema.get("labels") or []),
                },
                headers={"Content-Type": "application/json"},
            )
        desired_compat = str(schema["compatibility"])
        current_compat = (
            str(current.get("compatibility"))
            if current is not None and current.get("compatibility") is not None
            else None
        )
        if current_compat != desired_compat:
            rule_body = {
                "type": "COMPATIBILITY",
                "config": desired_compat,
            }
            updated = self._registry_request(
                "PUT",
                f"/{subject}/rules/COMPATIBILITY",
                token=token,
                json_body=rule_body,
                headers={"Content-Type": "application/json"},
                allow_404=True,
            )
            if updated is None:
                self._registry_request(
                    "POST",
                    f"/{subject}/rules",
                    token=token,
                    json_body=rule_body,
                    headers={"Content-Type": "application/json"},
                    allow_409=True,
                )

    def _delete_schema(self, subject: str, *, token: str) -> None:
        self._registry_request(
            "DELETE",
            f"/{subject}",
            token=token,
            allow_404=True,
        )

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        observed_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("stream adapter token is required")
        current = observed_state if observed_state is not None else None
        # Re-observe from the adapters for idempotent convergence; callers pass
        # the planned observed state but actual resources are authoritative.
        if current is not None and "topic" in current and "schema" in current:
            # The engine passes beforeState/afterState from the plan, not a live
            # observation, so derive the topic/schema names from the desired or
            # observed state without calling observe() on asset.
            topic_current = current.get("topic")
            schema_current = current.get("schema")
        else:
            topic_current = None
            schema_current = None
        # The engine passes planned states; to stay authoritative and
        # idempotent, look up the live resources using the target names.
        target_topic: Mapping[str, Any] | None = None
        target_schema: Mapping[str, Any] | None = None
        if desired_state is not None:
            target_topic = desired_state.get("topic")
            target_schema = desired_state.get("schema")
        live_topic_name = None
        if target_topic is not None:
            live_topic_name = str(target_topic["name"])
        elif topic_current is not None:
            live_topic_name = str(topic_current.get("name", ""))
        live_schema_subject = None
        if target_schema is not None:
            live_schema_subject = str(target_schema["subject"])
        elif schema_current is not None:
            live_schema_subject = str(schema_current.get("subject", ""))
        if live_topic_name:
            topic_current = self._observe_topic(live_topic_name)
        if live_schema_subject:
            schema_current = self._observe_schema(
                live_schema_subject, token=token
            )
        if desired_state is None:
            if schema_current is not None and live_schema_subject:
                self._delete_schema(live_schema_subject, token=token)
            if topic_current is not None and live_topic_name:
                self._kafka_call("delete_topic", live_topic_name)
            return None
        if target_topic is not None:
            self._ensure_topic(target_topic, topic_current)
        elif topic_current is not None and live_topic_name:
            self._kafka_call("delete_topic", live_topic_name)
        if target_schema is not None:
            self._ensure_schema(target_schema, schema_current, token=token)
        elif schema_current is not None and live_schema_subject:
            self._delete_schema(live_schema_subject, token=token)
        # Return the converged actual state using the plan's asset names. The
        # engine supplies state; re-observation is done by the next plan/apply.
        if target_topic is None and target_schema is None:
            return None
        return canonical_state(
            {
                "topic": canonical_state(target_topic),
                "schema": canonical_state(target_schema),
            }
        )
