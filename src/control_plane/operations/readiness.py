"""Dependency readiness probing for PostgreSQL, Flowable and OIDC/JWKS.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-OPS
# @arch-rel: REL-API-DB-07

Probes report only status, latency and sanitized reasons; DSNs, passwords,
tokens and raw exception messages are never included.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Mapping

__all__ = ["ReadinessProbe"]


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ReadinessProbe:
    def __init__(
        self,
        *,
        repository: Any | None = None,
        workflow_client: Any | None = None,
        verifier: Any | None = None,
        service: str = "control-plane-api",
        version: str = "0.0.0",
        environment: str = "development",
        checks: list[tuple[str, Callable[[], tuple[str, str | None]]]] | None = None,
        clock: Callable[[], str] = _now,
    ) -> None:
        self.repository = repository
        self.workflow_client = workflow_client
        self.verifier = verifier
        self.service = service
        self.version = version
        self.environment = environment
        self.clock = clock
        if checks is None:
            checks = [
                ("database", self._check_database),
                ("workflow_engine", self._check_workflow),
                ("identity_provider", self._check_identity),
            ]
        self._checks = list(checks)

    def _check_database(self) -> tuple[str, str | None]:
        if self.repository is None:
            return "not_configured", "database repository is not configured"
        ping = getattr(self.repository, "ping", None)
        if not callable(ping):
            return "not_configured", "database repository does not support ping"
        try:
            healthy = ping()
        except Exception as exc:  # noqa: BLE001 - sanitized dependency failure
            return "unhealthy", f"database probe failed ({exc.__class__.__name__})"
        return (
            ("healthy", None)
            if healthy is not False
            else ("unhealthy", "database ping returned false")
        )

    def _check_workflow(self) -> tuple[str, str | None]:
        if self.workflow_client is None:
            return "not_configured", "workflow engine client is not configured"
        ping = getattr(self.workflow_client, "ping", None)
        if not callable(ping):
            return "not_configured", "workflow client does not support ping"
        try:
            healthy = ping()
        except Exception as exc:  # noqa: BLE001 - sanitized dependency failure
            return "unhealthy", f"workflow probe failed ({exc.__class__.__name__})"
        return (
            ("healthy", None)
            if healthy
            else ("unhealthy", "workflow engine management endpoint failed")
        )

    def _check_identity(self) -> tuple[str, str | None]:
        if self.verifier is None:
            return "not_configured", "identity verifier is not configured"
        checker = getattr(self.verifier, "check_jwks", None)
        if not callable(checker):
            return "not_configured", "identity verifier does not support JWKS check"
        try:
            checker()
        except Exception as exc:  # noqa: BLE001 - sanitized dependency failure
            detail = getattr(exc, "detail", None)
            if not isinstance(detail, str) or len(detail) > 200:
                detail = f"JWKS check failed ({exc.__class__.__name__})"
            return "unhealthy", detail
        return "healthy", None

    def check(self) -> dict[str, Any]:
        dependencies: list[dict[str, Any]] = []
        for name, probe in self._checks:
            started = time.perf_counter()
            try:
                status, detail = probe()
            except Exception as exc:  # noqa: BLE001 - fail closed on probe bug
                status, detail = "unhealthy", f"probe error ({exc.__class__.__name__})"
            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            entry: dict[str, Any] = {
                "name": name,
                "critical": True,
                "status": status,
                "latencyMs": latency_ms,
            }
            if detail:
                entry["detail"] = detail
            dependencies.append(entry)
        ready = all(item["status"] == "healthy" for item in dependencies)
        return {
            "ready": ready,
            "status": "ok" if ready else "degraded",
            "service": self.service,
            "version": self.version,
            "environment": self.environment,
            "checkedAt": self.clock(),
            "dependencies": dependencies,
        }
