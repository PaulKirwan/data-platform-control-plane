from __future__ import annotations

import json

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.stream import (
    KafkaApicurioAdapter,
    parse_retention_ms,
)
from control_plane.delivery.deployer.planner import desired_stream_state
from tests.stream_fake import FakeApicurioRegistry, FakeKafkaAdmin
from tests.support import valid_stream_asset


def make_adapter(
    kafka: FakeKafkaAdmin,
    registry: FakeApicurioRegistry,
    **kwargs,
) -> KafkaApicurioAdapter:
    return KafkaApicurioAdapter(
        kafka_bootstrap_servers="kafka.test:9092",
        registry_url="http://registry.test",
        kafka_admin=kafka,
        transport=httpx.MockTransport(registry),
        timeout=1.0,
        **kwargs,
    )


def test_stream_desired_state_is_deterministic_and_validates_retention():
    asset = valid_stream_asset()
    state = desired_stream_state(asset)
    assert state["topic"] == {
        "name": "orders-events",
        "partitions": 6,
        "retentionMs": 7 * 24 * 60 * 60 * 1000,
        "cleanupPolicy": "delete",
    }
    schema = state["schema"]
    assert schema["subject"] == "orders-events-value"
    assert schema["type"] == "JSON"
    assert schema["compatibility"] == "BACKWARD"
    assert schema["name"] == "Orders Stream"
    assert "CONTRACT-ORDERS-STREAM" in schema["description"]
    assert schema["labels"] == sorted(
        [
            "control-plane",
            "classification:internal",
            "contract:CONTRACT-ORDERS-STREAM",
            "owner:orders-team",
            "project-profile:viewer",
            "service-principal:product-orders-runtime",
        ]
    )
    assert schema["content"]["$schema"] == "http://json-schema.org/draft-07/schema#"
    assert schema["content"]["properties"]["assetId"] == {
        "const": "orders-stream"
    }
    assert desired_stream_state(asset) == state
    custom = valid_stream_asset(
        configuration={
            "topic": "orders-events",
            "retention": "7 days",
            "schema": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
            },
        }
    )
    custom_state = desired_stream_state(custom)
    assert custom_state["schema"]["content"]["$schema"] == (
        "http://json-schema.org/draft-07/schema#"
    )
    assert custom_state["schema"]["content"]["$id"].endswith(
        "/orders-events-value.json"
    )
    unsupported = valid_stream_asset(
        configuration={
            "topic": "orders-events",
            "retention": "7 days",
            "schema": {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
            },
        }
    )
    with pytest.raises(ValidationError):
        desired_stream_state(unsupported)
    assert parse_retention_ms("15 minutes") == 900_000
    assert parse_retention_ms("2 hours") == 7_200_000
    with pytest.raises(ValidationError):
        parse_retention_ms("sometimes")


def test_stream_adapter_converges_topic_schema_updates_and_rolls_back():
    kafka = FakeKafkaAdmin()
    registry = FakeApicurioRegistry()
    adapter = make_adapter(kafka, registry)
    asset = valid_stream_asset()
    desired = desired_stream_state(asset)
    token = "sp-secret-token-value"

    assert adapter.observe(asset, token=token) is None
    created = adapter.converge(desired, None, token=token)
    assert created == desired
    assert kafka.topics["orders-events"] == {
        "partitions": 6,
        "retentionMs": 604_800_000,
        "cleanupPolicy": "delete",
    }
    artifact = registry.artifacts["orders-events-value"]
    assert artifact["content"] == desired["schema"]["content"]
    assert artifact["rules"] == {"COMPATIBILITY": "BACKWARD"}
    assert artifact["name"] == "Orders Stream"
    assert "CONTRACT-ORDERS-STREAM" in artifact["description"]
    assert artifact["labels"] == desired["schema"]["labels"]
    assert any(
        req["headers"].get("authorization") == f"Bearer {token}"
        for req in registry.requests
    )
    assert adapter.observe(asset, token=token) == desired

    kafka_writes = kafka.writes
    registry_writes = registry.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert kafka.writes == kafka_writes
    assert registry.writes == registry_writes

    updated_asset = valid_stream_asset(
        configuration={
            "topic": "orders-events",
            "retention": "3 days",
            "partitions": 6,
            "cleanupPolicy": "compact,delete",
            "schemaSubject": "orders-events-value",
            "schemaCompatibility": "FULL",
            "schema": {
                "type": "object",
                "required": ["order_id"],
                "properties": {"order_id": {"type": "string"}},
            },
        },
        owner="platform-team",
    )
    updated = desired_stream_state(updated_asset)
    converged = adapter.converge(updated, desired, token=token)
    assert converged == updated
    assert kafka.topics["orders-events"] == {
        "partitions": 6,
        "retentionMs": 259_200_000,
        "cleanupPolicy": "compact,delete",
    }
    assert registry.artifacts["orders-events-value"]["version"] == 2
    assert registry.artifacts["orders-events-value"]["rules"] == {
        "COMPATIBILITY": "FULL"
    }
    assert "owner:platform-team" in registry.artifacts["orders-events-value"]["labels"]
    assert adapter.observe(updated_asset, token=token) == updated

    restored = adapter.converge(desired, updated, token=token)
    assert restored == desired
    assert kafka.topics["orders-events"]["partitions"] == 6
    assert registry.artifacts["orders-events-value"]["rules"] == {
        "COMPATIBILITY": "BACKWARD"
    }

    removed = adapter.converge(
        None, adapter.observe(asset, token=token), token=token
    )
    assert removed is None
    assert kafka.topics == {}
    assert registry.artifacts == {}
    assert adapter.observe(asset, token=token) is None
    assert adapter.converge(None, desired, token=token) is None


def test_stream_adapter_rejects_partition_shrink_and_partial_rollback_restores():
    kafka = FakeKafkaAdmin()
    registry = FakeApicurioRegistry()
    adapter = make_adapter(kafka, registry)
    asset = valid_stream_asset()
    desired = desired_stream_state(asset)
    adapter.converge(desired, None, token="sp-token")
    smaller = json.loads(json.dumps(desired))
    smaller["topic"]["partitions"] = 2
    with pytest.raises(ValidationError):
        adapter.converge(smaller, desired, token="sp-token")
    assert kafka.topics["orders-events"]["partitions"] == 6

    # A pre-existing topic without a schema is preserved when the created
    # schema is rolled back.
    kafka2 = FakeKafkaAdmin()
    kafka2.topics["orders-events"] = {
        "partitions": 6,
        "retentionMs": 86_400_000,
        "cleanupPolicy": "delete",
    }
    registry2 = FakeApicurioRegistry()
    adapter2 = make_adapter(kafka2, registry2)
    before = adapter2.observe(asset, token="sp-token")
    assert before is not None and before["topic"] and before["schema"] is None
    after = adapter2.converge(desired, before, token="sp-token")
    assert after == desired
    restored = adapter2.converge(before, after, token="sp-token")
    assert restored == before
    assert "orders-events" in kafka2.topics
    assert kafka2.topics["orders-events"]["retentionMs"] == 86_400_000
    assert registry2.artifacts == {}


def test_stream_adapter_fails_closed_on_outages_without_leaking_tokens():
    kafka = FakeKafkaAdmin()
    registry = FakeApicurioRegistry()
    adapter = make_adapter(kafka, registry)
    asset = valid_stream_asset()
    token = "sp-secret-token-value"

    kafka.down = True
    with pytest.raises(DomainError) as broker_exc:
        adapter.observe(asset, token=token)
    assert broker_exc.value.status_code == 503
    assert broker_exc.value.code == "adapter_unavailable"
    assert token not in broker_exc.value.detail
    kafka.down = False

    registry.down = True
    with pytest.raises(DomainError) as registry_exc:
        adapter.observe(asset, token=token)
    assert registry_exc.value.status_code == 503
    assert registry_exc.value.code == "adapter_unavailable"
    assert token not in registry_exc.value.detail
