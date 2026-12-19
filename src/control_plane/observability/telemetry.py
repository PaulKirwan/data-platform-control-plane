"""Dependency-free OTLP/HTTP telemetry emitter for the control plane.

# @arch-rel: REL-API-DATAPLATFORM-01

Emission is asynchronous and fail-open: API and deployment mutations must not
fail when the platform collector is unavailable. Payloads follow the OTLP JSON
contract used by the platform collector.
"""
from __future__ import annotations

import json
import os
import queue
import secrets
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping

SCOPE_NAME = "data-platform-control-plane.telemetry"
SCOPE_VERSION = "1.0.0"
SEVERITY = {
    "TRACE": 1,
    "DEBUG": 5,
    "INFO": 9,
    "WARN": 13,
    "WARNING": 13,
    "ERROR": 17,
    "FATAL": 21,
}


def _now_ns() -> int:
    return time.time_ns()


def _value(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": str(value)}


def _attributes(values: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    return [
        {"key": str(key), "value": _value(value)}
        for key, value in (values or {}).items()
        if value is not None
    ]


class OTLPEmitter:
    def __init__(
        self,
        *,
        service: str,
        arch_id: str,
        endpoint: str | None = None,
        timeout: float = 1.0,
        max_queue: int = 2048,
        transport: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        if endpoint is None:
            endpoint = os.environ.get(
                "OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4318"
            )
        self.service = service
        self.arch_id = arch_id
        self.endpoint = (endpoint or "").rstrip("/")
        self.timeout = timeout
        self._transport = transport
        self._active = transport is not None or bool(self.endpoint)
        self._queue: "queue.Queue[tuple[str, dict[str, Any]]]" = queue.Queue(
            maxsize=max_queue
        )
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._active

    def _resource(self) -> dict[str, Any]:
        return {
            "attributes": _attributes(
                {
                    "service.name": self.service,
                    "service.namespace": "data-platform",
                    "service.instance.id": str(os.getpid()),
                    "d4.arch_id": self.arch_id,
                    "telemetry.sdk.name": "data-platform-control-plane-otlp",
                    "telemetry.sdk.language": "python",
                }
            )
        }

    def _post(self, path: str, payload: dict[str, Any]) -> None:
        if self._transport is not None:
            self._transport(path, payload)
            return
        request = urllib.request.Request(
            f"{self.endpoint}{path}",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            response.read(1)

    def _run(self) -> None:
        while True:
            path, payload = self._queue.get()
            try:
                self._post(path, payload)
            except Exception:  # noqa: BLE001 - telemetry is fail-open
                pass
            finally:
                self._queue.task_done()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._run, name="cp-otlp-exporter", daemon=True
                )
                self._worker.start()

    def _send(self, path: str, payload: dict[str, Any]) -> bool:
        if not self._active:
            return False
        self._ensure_worker()
        try:
            self._queue.put_nowait((path, payload))
            return True
        except queue.Full:
            return False

    def flush(self, timeout: float = 5.0) -> bool:
        if self._worker is None:
            return True
        deadline = time.monotonic() + timeout
        while self._queue.unfinished_tasks:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def emit_log(
        self,
        body: str,
        *,
        severity: str = "INFO",
        attributes: Mapping[str, Any] | None = None,
        kind: str = "log",
        trace_id: str | None = None,
        span_id: str | None = None,
    ) -> bool:
        number = SEVERITY.get(severity.upper(), SEVERITY["INFO"])
        record: dict[str, Any] = {
            "timeUnixNano": str(_now_ns()),
            "observedTimeUnixNano": str(_now_ns()),
            "severityNumber": number,
            "severityText": severity.upper(),
            "body": {"stringValue": body},
            "attributes": _attributes({"kind": kind, **(attributes or {})}),
        }
        if trace_id:
            record["traceId"] = trace_id
        if span_id:
            record["spanId"] = span_id
        payload = {
            "resourceLogs": [
                {
                    "resource": self._resource(),
                    "scopeLogs": [
                        {
                            "scope": {"name": SCOPE_NAME, "version": SCOPE_VERSION},
                            "logRecords": [record],
                        }
                    ],
                }
            ]
        }
        return self._send("/v1/logs", payload)

    def emit_audit(
        self, action: str, *, attributes: Mapping[str, Any] | None = None
    ) -> bool:
        return self.emit_log(
            action,
            severity="INFO",
            attributes=attributes,
            kind="audit",
        )

    def emit_metric(
        self,
        name: str,
        value: float,
        *,
        unit: str = "1",
        attributes: Mapping[str, Any] | None = None,
    ) -> bool:
        point = {
            "attributes": _attributes(attributes),
            "timeUnixNano": str(_now_ns()),
            "asDouble": float(value),
        }
        payload = {
            "resourceMetrics": [
                {
                    "resource": self._resource(),
                    "scopeMetrics": [
                        {
                            "scope": {"name": SCOPE_NAME, "version": SCOPE_VERSION},
                            "metrics": [
                                {
                                    "name": name,
                                    "unit": unit,
                                    "gauge": {"dataPoints": [point]},
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        return self._send("/v1/metrics", payload)

    def emit_trace(
        self,
        name: str,
        *,
        start_ns: int | None = None,
        end_ns: int | None = None,
        attributes: Mapping[str, Any] | None = None,
        status: str = "OK",
    ) -> tuple[str, str] | None:
        trace_id = secrets.token_hex(16)
        span_id = secrets.token_hex(8)
        start = start_ns or _now_ns()
        end = end_ns or start
        span = {
            "traceId": trace_id,
            "spanId": span_id,
            "name": name,
            "kind": 2,
            "startTimeUnixNano": str(start),
            "endTimeUnixNano": str(max(start, end)),
            "attributes": _attributes(attributes),
            "status": {"code": 1 if status.upper() == "OK" else 2},
        }
        payload = {
            "resourceSpans": [
                {
                    "resource": self._resource(),
                    "scopeSpans": [
                        {
                            "scope": {"name": SCOPE_NAME, "version": SCOPE_VERSION},
                            "spans": [span],
                        }
                    ],
                }
            ]
        }
        return (trace_id, span_id) if self._send("/v1/traces", payload) else None

    def record_request(
        self,
        method: str,
        path: str,
        status_code: int,
        duration_ms: float,
    ) -> None:
        span = self.emit_trace(
            f"{method} {path}",
            attributes={
                "http.method": method,
                "http.route": path,
                "http.status_code": status_code,
            },
            status="ERROR" if status_code >= 500 else "OK",
        )
        trace_id, span_id = span if span else (None, None)
        self.emit_log(
            f"{method} {path} {status_code}",
            severity="ERROR" if status_code >= 500 else "INFO",
            attributes={
                "http.method": method,
                "http.route": path,
                "http.status_code": status_code,
                "http.duration_ms": round(duration_ms, 3),
            },
            trace_id=trace_id,
            span_id=span_id,
        )
        self.emit_metric(
            "http.server.request.duration",
            duration_ms,
            unit="ms",
            attributes={
                "http.method": method,
                "http.route": path,
                "http.status_code": status_code,
            },
        )

    def attach_fastapi(self, app: Any) -> Any:
        @app.middleware("http")
        async def otlp_middleware(request: Any, call_next: Any) -> Any:
            if request.url.path in {"/metrics"}:
                return await call_next(request)
            start = time.time_ns()
            status_code = 500
            try:
                response = await call_next(request)
                status_code = response.status_code
                return response
            finally:
                duration_ms = (time.time_ns() - start) / 1_000_000
                try:
                    self.record_request(
                        request.method,
                        request.url.path,
                        status_code,
                        duration_ms,
                    )
                except Exception:  # noqa: BLE001 - telemetry is fail-open
                    pass

        return app
