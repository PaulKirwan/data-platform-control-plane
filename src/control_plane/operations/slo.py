"""Load and validate operations SLO/alert configuration.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-OPS
# @arch-rel: REL-API-DB-07

The configuration is validated against CONTRACT-CONTROL-PLANE-OPERATIONS and
semantic rules: required service coverage, unique IDs, alert references,
platform-alerts routing and existing runbook paths.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import jsonschema
import yaml

__all__ = [
    "DEFAULT_OPERATIONS_DIR",
    "OperationsConfigError",
    "load_operations_config",
    "validate_operations_config",
]

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OPERATIONS_DIR = REPO_ROOT / "config" / "operations"
SCHEMA_PATH = REPO_ROOT / "contracts" / "operations.schema.json"
REQUIRED_SERVICES = frozenset(
    {
        "control-plane-api",
        "control-plane-deployer",
        "postgresql",
        "flowable",
        "oidc-idp",
        "deployment-adapters",
    }
)


class OperationsConfigError(ValueError):
    """Raised when operations configuration is invalid or unsafe."""


def _schema_errors(config: Any) -> list[str]:
    try:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # pragma: no cover - repo contract missing
        raise OperationsConfigError(
            f"operations contract schema unavailable: {exc.__class__.__name__}"
        ) from exc
    validator = jsonschema.Draft202012Validator(schema)
    errors: list[str] = []
    for error in sorted(validator.iter_errors(config), key=lambda item: list(item.path)):
        location = ".".join(str(part) for part in error.path) or "$"
        errors.append(f"{location}: {error.message}")
    return errors


def validate_operations_config(
    config: Any, *, base_dir: str | Path | None = None
) -> dict[str, Any]:
    if not isinstance(config, Mapping):
        raise OperationsConfigError("operations configuration must be an object")
    errors = _schema_errors(config)
    if errors:
        raise OperationsConfigError("; ".join(errors))
    normalized = dict(config)
    slos = list(normalized.get("slos") or [])
    alerts = list(normalized.get("alerts") or [])
    root = Path(base_dir) if base_dir is not None else REPO_ROOT

    slo_ids: list[str] = [str(item.get("id")) for item in slos]
    alert_ids: list[str] = [str(item.get("id")) for item in alerts]
    if len(set(slo_ids)) != len(slo_ids):
        errors.append("duplicate SLO id detected")
    if len(set(alert_ids)) != len(alert_ids):
        errors.append("duplicate alert id detected")
    services = {str(item.get("service")) for item in slos}
    missing_services = sorted(REQUIRED_SERVICES - services)
    if missing_services:
        errors.append(
            "missing SLO coverage for required services: "
            + ", ".join(missing_services)
        )
    known = set(slo_ids)
    for item in slos:
        if item.get("alertRoute") != "platform-alerts":
            errors.append(
                f"SLO {item.get('id')!r} must route alerts to platform-alerts"
            )
        runbook = item.get("runbook")
        if not isinstance(runbook, str) or not (root / runbook).is_file():
            errors.append(f"SLO {item.get('id')!r} runbook not found: {runbook}")
    for item in alerts:
        if item.get("sloId") not in known:
            errors.append(
                f"alert {item.get('id')!r} references unknown SLO {item.get('sloId')!r}"
            )
        if item.get("route") != "platform-alerts":
            errors.append(
                f"alert {item.get('id')!r} must route to platform-alerts"
            )
        runbook = item.get("runbook")
        if not isinstance(runbook, str) or not (root / runbook).is_file():
            errors.append(
                f"alert {item.get('id')!r} runbook not found: {runbook}"
            )
    if errors:
        raise OperationsConfigError("; ".join(errors))
    return normalized


def load_operations_config(
    config_dir: str | Path | None = None,
    *,
    base_dir: str | Path | None = None,
) -> dict[str, Any]:
    directory = Path(config_dir) if config_dir is not None else DEFAULT_OPERATIONS_DIR
    path = directory / "operations.yaml"
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise OperationsConfigError(
            f"operations configuration unavailable at {path.name}"
        ) from exc
    except yaml.YAMLError as exc:
        raise OperationsConfigError(
            f"operations configuration is not valid YAML: {exc.__class__.__name__}"
        ) from exc
    return validate_operations_config(raw, base_dir=base_dir)
