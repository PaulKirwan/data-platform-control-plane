from __future__ import annotations

from control_plane.observability.telemetry import OTLPEmitter


# Test_REL_API_DATAPLATFORM_01 — emit OTLP logs, metrics, traces and audit events.
def test_REL_API_DATAPLATFORM_01_EmitOtlpTelemetryPayloads():
    captured: list[tuple[str, dict]] = []
    emitter = OTLPEmitter(
        service="control-plane-api",
        arch_id="SYS-CONTROL-PLANE.CNT-API",
        transport=lambda path, payload: captured.append((path, payload)),
    )
    assert emitter.emit_log(
        "asset updated",
        severity="INFO",
        attributes={"asset.id": "orders"},
    )
    assert emitter.emit_audit(
        "asset.updated",
        attributes={"audit.event_id": "evt-1", "audit.outcome": "success"},
    )
    assert emitter.emit_metric(
        "audit.events",
        1.0,
        unit="1",
        attributes={"action": "asset.updated"},
    )
    assert emitter.emit_trace(
        "asset update",
        attributes={"asset.id": "orders"},
    ) is not None
    emitter.record_request("GET", "/health", 200, 1.5)
    assert emitter.flush(timeout=2)

    paths = [path for path, _ in captured]
    assert "/v1/logs" in paths
    assert "/v1/metrics" in paths
    assert "/v1/traces" in paths
    logs = [
        payload
        for path, payload in captured
        if path == "/v1/logs"
    ]
    audit_record = logs[0]["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
    assert audit_record["body"]["stringValue"] == "asset updated"
    attributes = {
        item["key"]: item["value"]
        for item in audit_record["attributes"]
    }
    assert attributes["kind"] == {"stringValue": "log"}
    resource_attrs = {
        item["key"]: item["value"]
        for item in logs[0]["resourceLogs"][0]["resource"]["attributes"]
    }
    assert resource_attrs["service.name"] == {"stringValue": "control-plane-api"}
    assert resource_attrs["d4.arch_id"] == {
        "stringValue": "SYS-CONTROL-PLANE.CNT-API"
    }


def test_telemetry_is_fail_open_and_can_be_disabled():
    disabled = OTLPEmitter(
        service="control-plane-api",
        arch_id="SYS-CONTROL-PLANE.CNT-API",
        endpoint="",
    )
    assert disabled.enabled is False
    assert disabled.emit_log("ignored") is False
    assert disabled.flush() is True

    def broken_transport(path, payload):
        raise OSError("collector down")

    degraded = OTLPEmitter(
        service="control-plane-api",
        arch_id="SYS-CONTROL-PLANE.CNT-API",
        transport=broken_transport,
    )
    assert degraded.emit_log("still accepted")
    assert degraded.flush(timeout=2) is True
