from __future__ import annotations

import base64
import json

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.logging import LoggingGrafanaAdapter
from control_plane.delivery.deployer.planner import desired_logging_state
from tests.logging_fake import FakeGrafana
from tests.stream_fake import FakeKafkaAdmin
from tests.support import valid_logging_asset


def make_adapter(
    kafka: FakeKafkaAdmin,
    grafana: FakeGrafana,
    **kwargs,
) -> LoggingGrafanaAdapter:
    return LoggingGrafanaAdapter(
        kafka_bootstrap_servers="kafka.test:9092",
        grafana_url="http://grafana.test",
        kafka_admin=kafka,
        username="admin",
        password="secret-grafana-password",
        transport=httpx.MockTransport(grafana),
        timeout=1.0,
        **kwargs,
    )


def test_logging_desired_state_is_deterministic_and_validates_config():
    asset = valid_logging_asset()
    state = desired_logging_state(asset)
    assert state["topic"] == {
        "name": "telemetry.live.audit",
        "retentionMs": 30 * 86_400_000,
        "cleanupPolicy": "delete",
    }
    assert state["observabilityTable"] == "obs.audit"
    dashboard = state["dashboard"]
    assert dashboard["uid"].startswith("cp-log-")
    assert len(dashboard["uid"]) <= 40
    assert dashboard["folderTitle"] == "Platform"
    assert dashboard["schemaVersion"] == 39
    assert dashboard["title"] == "Orders Logging - platform.audit"
    assert "dataset:platform.audit" in dashboard["tags"]
    assert "table:obs.audit" in dashboard["tags"]
    assert "owner:orders-team" in dashboard["tags"]
    assert "alert-route:platform-alerts" in dashboard["tags"]
    content = dashboard["panels"][0]["options"]["content"]
    assert "platform.audit" in content
    assert "telemetry.live.audit" in content
    assert "obs.audit" in content
    assert "30 days" in content
    assert "standard" in content
    assert "internal" in content
    assert "platform-alerts" in content
    assert "CONTRACT-ORDERS-LOGGING" in content
    assert desired_logging_state(asset) == state

    custom = valid_logging_asset(
        configuration={
            "dataset": "platform.logs",
            "retention": "7 days",
            "redactionPolicy": "strict",
            "classificationFilter": ["internal", "confidential"],
            "alertRoute": "orders-alerts",
        }
    )
    custom_state = desired_logging_state(custom)
    assert custom_state["topic"]["name"] == "telemetry.live.logs"
    assert custom_state["observabilityTable"] == "obs.logs"
    assert custom_state["topic"]["retentionMs"] == 604_800_000
    content = custom_state["dashboard"]["panels"][0]["options"]["content"]
    assert "confidential, internal" in content
    assert "strict" in content
    assert "orders-alerts" in content

    for bad_config in (
        {"dataset": "custom.audit", "retention": "7 days"},
        {"dataset": "platform.audit", "retention": "sometimes"},
        {
            "dataset": "platform.audit",
            "retention": "7 days",
            "classificationFilter": ["secret"],
        },
        {
            "dataset": "platform.audit",
            "retention": "7 days",
            "classificationFilter": [],
        },
    ):
        with pytest.raises(ValidationError):
            desired_logging_state(valid_logging_asset(configuration=bad_config))


def test_logging_adapter_converges_topic_dashboard_updates_and_rolls_back():
    kafka = FakeKafkaAdmin()
    kafka.topics["telemetry.live.audit"] = {
        "partitions": 1,
        "retentionMs": 604_800_000,
        "cleanupPolicy": "delete",
    }
    grafana = FakeGrafana()
    adapter = make_adapter(kafka, grafana)
    asset = valid_logging_asset()
    desired = desired_logging_state(asset)
    token = "sp-secret-token-value"

    before = adapter.observe(asset, token=token)
    assert before is not None
    assert before["topic"] == {
        "name": "telemetry.live.audit",
        "retentionMs": 604_800_000,
        "cleanupPolicy": "delete",
    }
    assert before["dashboard"] is None

    created = adapter.converge(desired, before, token=token)
    assert created == desired
    assert kafka.topics["telemetry.live.audit"]["retentionMs"] == 30 * 86_400_000
    assert kafka.topics["telemetry.live.audit"]["partitions"] == 1
    uid = desired["dashboard"]["uid"]
    dashboard = grafana.dashboards[uid]
    assert dashboard["title"] == "Orders Logging - platform.audit"
    assert dashboard["tags"] == desired["dashboard"]["tags"]
    assert grafana.folder_by_uid[uid] == "Platform"
    expected_auth = "Basic " + base64.b64encode(
        b"admin:secret-grafana-password"
    ).decode()
    assert any(
        req["headers"].get("authorization") == expected_auth
        for req in grafana.requests
    )
    assert all(
        req["headers"].get("authorization") != f"Bearer {token}"
        for req in grafana.requests
    )
    assert adapter.observe(asset, token=token) == desired

    kafka_writes = kafka.writes
    grafana_writes = grafana.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert kafka.writes == kafka_writes
    assert grafana.writes == grafana_writes

    updated_asset = valid_logging_asset(
        name="Orders Logging V2",
        owner="platform-team",
        configuration={
            "dataset": "platform.audit",
            "retention": "14 days",
            "redactionPolicy": "strict",
            "classificationFilter": ["internal", "confidential"],
            "alertRoute": "orders-alerts",
        },
    )
    updated = desired_logging_state(updated_asset)
    converged = adapter.converge(updated, desired, token=token)
    assert converged == updated
    assert kafka.topics["telemetry.live.audit"]["retentionMs"] == 14 * 86_400_000
    assert grafana.dashboards[uid]["title"] == "Orders Logging V2 - platform.audit"
    assert "owner:platform-team" in grafana.dashboards[uid]["tags"]
    assert "strict" in grafana.dashboards[uid]["panels"][0]["options"]["content"]
    assert adapter.observe(updated_asset, token=token) == updated

    restored = adapter.converge(desired, updated, token=token)
    assert restored == desired
    assert kafka.topics["telemetry.live.audit"]["retentionMs"] == 30 * 86_400_000
    assert grafana.dashboards[uid]["title"] == "Orders Logging - platform.audit"
    assert "owner:orders-team" in grafana.dashboards[uid]["tags"]
    assert adapter.observe(asset, token=token) == desired


def test_logging_adapter_creates_and_deletes_new_sink_and_fails_closed():
    kafka = FakeKafkaAdmin()
    grafana = FakeGrafana()
    adapter = make_adapter(kafka, grafana)
    asset = valid_logging_asset(
        configuration={
            "dataset": "platform.cp-e2e",
            "retention": "7 days",
            "redactionPolicy": "strict",
        }
    )
    desired = desired_logging_state(asset)
    assert adapter.observe(asset, token="sp-token") is None
    assert adapter.converge(desired, None, token="sp-token") == desired
    assert "telemetry.live.cp-e2e" in kafka.topics
    assert desired["dashboard"]["uid"] in grafana.dashboards
    removed = adapter.converge(None, desired, token="sp-token")
    assert removed is None
    assert "telemetry.live.cp-e2e" not in kafka.topics
    assert grafana.dashboards == {}
    assert adapter.observe(asset, token="sp-token") is None

    password = "secret-grafana-password"
    grafana.down = True
    with pytest.raises(DomainError) as down_exc:
        adapter.observe(asset, token="sp-token")
    assert down_exc.value.status_code == 503
    assert down_exc.value.code == "adapter_unavailable"
    assert password not in down_exc.value.detail
    grafana.down = False
    grafana.reject_auth = True
    with pytest.raises(DomainError) as auth_exc:
        adapter.observe(asset, token="sp-token")
    assert auth_exc.value.status_code == 503
    assert auth_exc.value.code == "adapter_unavailable"
    assert password not in auth_exc.value.detail
    grafana.reject_auth = False

    kafka.topics["telemetry.live.cp-e2e"] = {
        "partitions": 1,
        "retentionMs": 86_400_000,
        "cleanupPolicy": "delete",
    }
    kafka.down = True
    with pytest.raises(DomainError) as broker_exc:
        adapter.observe(asset, token="sp-token")
    assert broker_exc.value.status_code == 503
    assert broker_exc.value.code == "adapter_unavailable"
    assert "sp-token" not in broker_exc.value.detail
