"""Domain error types shared by control-plane services and the API."""
from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Structured domain failure mapped to the API error envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        *,
        details: Any | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.details = details


class NotFoundError(DomainError):
    def __init__(self, detail: str = "resource not found") -> None:
        super().__init__(404, "not_found", detail)


class ConflictError(DomainError):
    def __init__(self, detail: str, *, details: Any | None = None) -> None:
        super().__init__(409, "conflict", detail, details=details)


class ValidationError(DomainError):
    def __init__(
        self, detail: str = "validation failed", *, details: Any | None = None
    ) -> None:
        super().__init__(422, "validation_error", detail, details=details)


class RepositoryUnavailableError(DomainError):
    def __init__(self, detail: str = "metadata store is not configured") -> None:
        super().__init__(503, "repository_unavailable", detail)


class ServiceUnavailableError(DomainError):
    def __init__(
        self, detail: str = "required dependency is unavailable", code: str = "dependency_unavailable"
    ) -> None:
        super().__init__(503, code, detail)


class PreconditionRequiredError(DomainError):
    def __init__(self, detail: str = "If-Match version header is required") -> None:
        super().__init__(428, "precondition_required", detail)
