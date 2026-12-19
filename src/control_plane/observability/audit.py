"""Immutable audit recording with initiator/executed-as attribution.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-AUDIT
# @arch-rel: REL-API-DB-03

Every control-plane mutation records both the human/user or service-principal
`initiator` and the `executed_as` product service principal, together with the
versioned project profiles that granted access, outcome, rationale and
correlation ID. Sensitive metadata keys and bearer tokens are redacted before
persistence or telemetry export.
"""
from __future__ import annotations

import copy
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

from ..identity.oidc import Principal
from ..identity.profiles import ProjectProfile


SENSITIVE_KEY_PARTS = (
    "token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "api_key",
    "apikey",
    "credential",
    "cookie",
    "private_key",
    "client_secret",
)


def _redact_value(value: Any, key: str = "") -> Any:
    lowered = key.lower()
    if any(part in lowered for part in SENSITIVE_KEY_PARTS):
        return "[REDACTED]"
    if isinstance(value, str) and value.lower().startswith("bearer "):
        return "[REDACTED]"
    if isinstance(value, Mapping):
        return {
            str(k): _redact_value(v, str(k)) for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [_redact_value(item) for item in value]
    return value


def redact_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    if not metadata:
        return {}
    return {
        str(key): _redact_value(value, str(key))
        for key, value in metadata.items()
    }


class AuditStore(Protocol):
    def append(self, event: dict[str, Any]) -> None: ...
    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]: ...


class MemoryAuditStore:
    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def append(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._events.append(copy.deepcopy(event))

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._events[-limit:])


class JsonlAuditStore:
    """Append-only JSONL audit store for the Stage 1 baseline.

    Replaced by the PostgreSQL immutable audit table in Stage 2; keeping it
    append-only with no update/delete API preserves the audit contract now.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, event: dict[str, Any]) -> None:
        line = json.dumps(event, separators=(",", ":"), sort_keys=True)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        events: list[dict[str, Any]] = []
        for line in lines[-limit:]:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                events.append(event)
        return events


class PostgresAuditStore:
    """Append-only PostgreSQL audit store (audit_events has an immutability trigger)."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def append(self, event: dict[str, Any]) -> None:
        import psycopg
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb

        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            conn.execute(
                """
                INSERT INTO audit_events (
                    event_version, event_id, occurred_at, service, environment,
                    action, resource_type, resource_id, outcome,
                    initiator_subject, initiator_kind, executed_as_subject,
                    executed_as_kind, project_profiles, rationale,
                    correlation_id, metadata
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s
                )
                """,
                (
                    event.get("event_version", "1.0"),
                    event["event_id"],
                    event["timestamp"],
                    event["service"],
                    event["environment"],
                    event["action"],
                    event["resource"]["type"],
                    event["resource"]["id"],
                    event["outcome"],
                    event["initiator"]["subject"],
                    event["initiator"]["kind"],
                    event["executed_as"]["subject"],
                    event["executed_as"]["kind"],
                    Jsonb(event.get("project_profiles") or []),
                    event.get("rationale"),
                    event["correlation_id"],
                    Jsonb(event.get("metadata") or {}),
                ),
            )

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM audit_events ORDER BY seq DESC LIMIT %s
                ) recent ORDER BY seq ASC
                """,
                (limit,),
            ).fetchall()
        events: list[dict[str, Any]] = []
        for row in rows:
            occurred = row["occurred_at"]
            timestamp = (
                occurred.astimezone(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
                if isinstance(occurred, datetime)
                else str(occurred)
            )
            events.append(
                {
                    "event_version": row["event_version"],
                    "event_id": row["event_id"],
                    "timestamp": timestamp,
                    "service": row["service"],
                    "environment": row["environment"],
                    "action": row["action"],
                    "resource": {
                        "type": row["resource_type"],
                        "id": row["resource_id"],
                    },
                    "outcome": row["outcome"],
                    "initiator": {
                        "subject": row["initiator_subject"],
                        "kind": row["initiator_kind"],
                    },
                    "executed_as": {
                        "subject": row["executed_as_subject"],
                        "kind": row["executed_as_kind"],
                    },
                    "project_profiles": list(row["project_profiles"] or []),
                    "rationale": row["rationale"],
                    "correlation_id": row["correlation_id"],
                    "metadata": row["metadata"] or {},
                }
            )
        return events


def _default_clock() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _default_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _profile_ref(item: ProjectProfile | Mapping[str, Any]) -> dict[str, str]:
    if isinstance(item, ProjectProfile):
        return {"name": item.name, "version": item.version}
    return {
        "name": str(item.get("name", "")),
        "version": str(item.get("version", "")),
    }


class AuditRecorder:
    def __init__(
        self,
        store: AuditStore,
        *,
        service: str,
        environment: str,
        telemetry: Any | None = None,
        arch_id: str = "SYS-CONTROL-PLANE.CNT-API.CMP-AUDIT",
        clock: Callable[[], str] | None = None,
        id_factory: Callable[[str], str] | None = None,
    ) -> None:
        self.store = store
        self.service = service
        self.environment = environment
        self.telemetry = telemetry
        self.arch_id = arch_id
        self._clock = clock or _default_clock
        self._id = id_factory or _default_id

    def record(
        self,
        principal: Principal,
        action: str,
        resource_type: str,
        resource_id: str,
        *,
        outcome: str = "success",
        executed_as: Principal | None = None,
        profiles: Sequence[ProjectProfile | Mapping[str, Any]] = (),
        rationale: str | None = None,
        correlation_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        executor = executed_as or principal
        event: dict[str, Any] = {
            "event_version": "1.0",
            "event_id": self._id("evt"),
            "timestamp": self._clock(),
            "service": self.service,
            "environment": self.environment,
            "action": action,
            "resource": {"type": resource_type, "id": resource_id},
            "outcome": outcome,
            "initiator": principal.as_audit_actor(),
            "executed_as": executor.as_audit_actor(),
            "project_profiles": [_profile_ref(item) for item in profiles],
            "rationale": rationale,
            "correlation_id": correlation_id or self._id("corr"),
            "metadata": redact_metadata(metadata),
        }
        self.store.append(event)
        if self.telemetry is not None:
            try:
                self.telemetry.emit_audit(
                    self.service,
                    self.arch_id,
                    action,
                    attributes={
                        "audit.event_id": event["event_id"],
                        "audit.outcome": outcome,
                        "audit.initiator": principal.subject,
                        "audit.initiator.kind": principal.kind,
                        "audit.executed_as": executor.subject,
                        "audit.executed_as.kind": executor.kind,
                        "audit.correlation_id": event["correlation_id"],
                        "audit.resource.type": resource_type,
                        "audit.resource.id": resource_id,
                    },
                )
            except Exception:  # noqa: BLE001 - telemetry is fail-open
                pass
        return copy.deepcopy(event)
