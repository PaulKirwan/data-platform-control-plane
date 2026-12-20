"""Governed source-connection validation and table discovery.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-CATALOG
# @arch-rel: REL-API-DB-03

Source credentials are never accepted by the API or stored in metadata. A
source connection carries a host/database/schema and a ``secret://`` reference
resolved through the provider-neutral secret broker. Validation and discovery
fail closed with redacted errors so secret material cannot leak into API
responses, audit records or telemetry.
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Protocol

import psycopg

from ...core.errors import DomainError, ServiceUnavailableError, ValidationError
from ...persistence.repository import ControlPlaneRepository, utc_now
from ...secrets.broker import SecretBroker, validate_secret_reference


class SourceConnectionProbe(Protocol):
    def validate(self, connection: Mapping[str, Any]) -> None: ...

    def discover_tables(
        self, connection: Mapping[str, Any]
    ) -> list[dict[str, str]]: ...


class PostgresSourceProbe:
    """Validate and inspect a PostgreSQL source using its secret reference."""

    def __init__(
        self,
        secret_broker: SecretBroker,
        *,
        timeout: float = 5.0,
        connect_timeout: int = 3,
    ) -> None:
        self.secret_broker = secret_broker
        self.timeout = timeout
        self.connect_timeout = max(1, int(connect_timeout))

    def _connect_params(self, connection: Mapping[str, Any]) -> dict[str, Any]:
        reference = validate_secret_reference(str(connection["secretRef"]))
        if self.secret_broker is None:
            raise ServiceUnavailableError(
                "secret broker is not configured", code="secret_unavailable"
            )
        resolved = self.secret_broker.resolve(reference)
        if not isinstance(resolved, str) or not resolved:
            raise ServiceUnavailableError(
                "secret broker returned no value", code="secret_unavailable"
            )
        if resolved.startswith(("postgres://", "postgresql://")):
            return {"conninfo": resolved, "connect_timeout": self.connect_timeout}
        try:
            payload = json.loads(resolved)
        except ValueError:
            payload = None
        if isinstance(payload, Mapping):
            if isinstance(payload.get("conninfo"), str):
                return {
                    "conninfo": str(payload["conninfo"]),
                    "connect_timeout": self.connect_timeout,
                }
            params: dict[str, Any] = {
                "host": str(payload.get("host") or connection["host"]),
                "port": int(payload.get("port") or connection["port"]),
                "dbname": str(payload.get("database") or connection["database"]),
                "user": str(payload.get("username") or connection["username"]),
                "connect_timeout": self.connect_timeout,
            }
            if payload.get("password") is not None:
                params["password"] = str(payload["password"])
            return params
        return {
            "host": str(connection["host"]),
            "port": int(connection["port"]),
            "dbname": str(connection["database"]),
            "user": str(connection["username"]),
            "password": resolved,
            "connect_timeout": self.connect_timeout,
        }

    def validate(self, connection: Mapping[str, Any]) -> None:
        params = self._connect_params(connection)
        with psycopg.connect(**params) as conn:
            conn.execute("SELECT 1").fetchone()

    def discover_tables(
        self, connection: Mapping[str, Any]
    ) -> list[dict[str, str]]:
        params = self._connect_params(connection)
        schema = str(connection["schema"])
        with psycopg.connect(**params) as conn:
            rows = conn.execute(
                "SELECT table_schema, table_name "
                "FROM information_schema.tables "
                "WHERE table_schema = %s AND table_type = 'BASE TABLE' "
                "ORDER BY table_name",
                (schema,),
            ).fetchall()
        tables: list[dict[str, str]] = []
        for row in rows:
            schema_name = row[0] if not isinstance(row, Mapping) else row.get("table_schema")
            table_name = row[1] if not isinstance(row, Mapping) else row.get("table_name")
            if isinstance(schema_name, str) and isinstance(table_name, str):
                tables.append({"schema": schema_name, "table": table_name})
        return tables


class SourceConnectionService:
    def __init__(
        self,
        repository: ControlPlaneRepository,
        probe: SourceConnectionProbe | None = None,
    ) -> None:
        self.repository = repository
        self.probe = probe

    def validate(self, connection_id: str) -> dict[str, Any]:
        connection = self.repository.get_source_connection(connection_id)
        if connection is None:
            raise DomainError(404, "not_found", f"source connection {connection_id!r} not found")
        if self.probe is None:
            raise ServiceUnavailableError(
                "source connection validation is not configured",
                code="source_probe_unavailable",
            )
        try:
            self.probe.validate(connection)
        except ServiceUnavailableError as exc:
            safe_error = (
                "source connection authentication unavailable"
                if exc.code == "secret_broker_auth_unavailable"
                else "source connection validation unavailable"
            )
            self.repository.update_source_connection_validation(
                connection_id,
                status="failed",
                last_error=safe_error,
            )
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed with redacted detail
            self.repository.update_source_connection_validation(
                connection_id,
                status="failed",
                last_error="source connection validation failed",
            )
            raise DomainError(
                422,
                "source_connection_invalid",
                "source connection validation failed",
                details=[
                    {
                        "path": "connection",
                        "message": "source connection could not be validated",
                    }
                ],
            ) from exc
        return self.repository.update_source_connection_validation(
            connection_id,
            status="validated",
            validated_at=utc_now(),
            last_error=None,
        )

    def discover_tables(self, connection_id: str) -> dict[str, Any]:
        connection = self.repository.get_source_connection(connection_id)
        if connection is None:
            raise DomainError(404, "not_found", f"source connection {connection_id!r} not found")
        if connection["status"] != "validated":
            raise ValidationError(
                "validate the source connection before discovering tables",
                details=[
                    {
                        "path": "status",
                        "message": "connection must be validated before table discovery",
                    }
                ],
            )
        if self.probe is None:
            raise ServiceUnavailableError(
                "source connection discovery is not configured",
                code="source_probe_unavailable",
            )
        try:
            tables = self.probe.discover_tables(connection)
        except ServiceUnavailableError:
            self.repository.update_source_connection_validation(
                connection_id,
                status="failed",
                last_error="source table discovery unavailable",
            )
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed with redacted detail
            self.repository.update_source_connection_validation(
                connection_id,
                status="failed",
                last_error="source table discovery failed",
            )
            raise DomainError(
                422,
                "source_connection_invalid",
                "source table discovery failed",
                details=[
                    {
                        "path": "connection",
                        "message": "source tables could not be discovered",
                    }
                ],
            ) from exc
        cleaned = [
            {"schema": str(item["schema"]), "table": str(item["table"])}
            for item in tables
            if isinstance(item, Mapping) and item.get("schema") and item.get("table")
        ]
        return self.repository.update_source_connection_tables(
            connection_id, cleaned
        )
