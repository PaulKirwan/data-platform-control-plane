from __future__ import annotations

import json
from pathlib import Path

from control_plane.observability.audit import (
    AuditRecorder,
    JsonlAuditStore,
    MemoryAuditStore,
    redact_metadata,
)
from control_plane.identity.oidc import Principal
from control_plane.identity.profiles import ProjectProfile


def principal(subject="alice", kind="user") -> Principal:
    return Principal(
        subject=subject,
        kind=kind,
        display_name=subject,
        groups=frozenset({"product-builders"}),
        audiences=frozenset({"control-plane"}),
    )


def test_audit_record_captures_initiator_executed_as_and_profiles():
    store = MemoryAuditStore()
    sequence = iter(["evt-1", "corr-1", "evt-2", "corr-2"])
    recorder = AuditRecorder(
        store,
        service="control-plane-api",
        environment="test",
        clock=lambda: "2026-12-19T12:00:00Z",
        id_factory=lambda _prefix: next(sequence),
    )
    profile = ProjectProfile(
        name="builder",
        version="1.0",
        description="builder",
        permissions=frozenset({"asset.write"}),
    )
    event = recorder.record(
        principal("alice", "user"),
        action="asset.published",
        resource_type="asset",
        resource_id="orders-db",
        executed_as=principal("product-orders-deploy", "service_principal"),
        profiles=[profile],
        rationale="publish approved data product",
        correlation_id="corr-fixed",
        metadata={
            "workspace": "orders",
            "authorization": "Bearer super-secret-token",
            "nested": {"client_secret": "shh", "safe": 1},
        },
    )
    assert event["event_id"] == "evt-1"
    assert event["service"] == "control-plane-api"
    assert event["environment"] == "test"
    assert event["initiator"] == {"subject": "alice", "kind": "user"}
    assert event["executed_as"] == {
        "subject": "product-orders-deploy",
        "kind": "service_principal",
    }
    assert event["project_profiles"] == [{"name": "builder", "version": "1.0"}]
    assert event["correlation_id"] == "corr-fixed"
    assert event["resource"] == {"type": "asset", "id": "orders-db"}
    assert event["metadata"]["authorization"] == "[REDACTED]"
    assert event["metadata"]["nested"]["client_secret"] == "[REDACTED]"
    assert event["metadata"]["nested"]["safe"] == 1
    assert json.dumps(event)
    assert store.list_recent() == [event]


def test_redaction_removes_bearer_strings_and_sensitive_nested_keys():
    redacted = redact_metadata(
        {
            "safe": "hello",
            "note": "Bearer abc123",
            "api_key": "value",
            "items": [{"password": "p"}, "Bearer zzz"],
        }
    )
    assert redacted["safe"] == "hello"
    assert redacted["note"] == "[REDACTED]"
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["items"] == [{"password": "[REDACTED]"}, "[REDACTED]"]


def test_jsonl_audit_store_is_append_only_and_lists_recent(tmp_path: Path):
    path = tmp_path / "audit" / "audit.jsonl"
    store = JsonlAuditStore(path)
    recorder = AuditRecorder(
        store,
        service="control-plane-api",
        environment="test",
        clock=lambda: "2026-12-19T12:00:00Z",
    )
    for index in range(3):
        recorder.record(
            principal(),
            action="asset.updated",
            resource_type="asset",
            resource_id=f"asset-{index}",
        )
    events = store.list_recent(limit=2)
    assert [event["resource"]["id"] for event in events] == ["asset-1", "asset-2"]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert all(json.loads(line)["event_version"] == "1.0" for line in lines)
