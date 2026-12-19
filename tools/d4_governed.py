"""Shared loading and validation for D4 governed-intent artifacts.

EWPs, contract indexes, and evidence records are separate versioned artifacts.
They reuse the sidecar model for architecture identity but never modify it.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_model import (  # noqa: E402
    ID_PATTERNS,
    ModelError,
    apply_defaults,
    check_schema_version,
    collect_entities,
    load_sidecar_file,
    load_sidecar_text,
    placeholder_count,
    validate_model,
    validate_schema,
)

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"
ARCH_SCHEMA = "d4-arch.schema.json"


class GovernedError(Exception):
    """A governed-intent artifact cannot be loaded or validated."""

    def __init__(self, code: str, message: str, path: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = path


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    message: str
    path: str = ""
    subject: str = ""

    def to_dict(self) -> Dict[str, str]:
        payload = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        if self.path:
            payload["path"] = self.path
        if self.subject:
            payload["subject"] = self.subject
        return payload


@dataclass
class ArchitectureContext:
    models: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    entities: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    owners: Dict[str, str] = field(default_factory=dict)
    findings: List[Finding] = field(default_factory=list)

    def has(self, entity_id: str) -> bool:
        return entity_id in self.entities

    def kind(self, entity_id: str) -> Optional[str]:
        entity = self.entities.get(entity_id)
        if entity is None:
            return None
        return entity.get("kind")


def _normalize_yaml(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _normalize_yaml(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_yaml(item) for item in value]
    return value


def load_yaml(path: str | Path, code: str = "D4-G000") -> Dict[str, Any]:
    resolved = Path(path).expanduser().resolve()
    try:
        text = resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise GovernedError(code, f"cannot read {resolved}: {exc}",
                            str(resolved)) from exc
    try:
        data = load_sidecar_text(text, str(resolved))
    except ModelError as exc:
        raise GovernedError(code,
                            f"YAML parse error: {exc.diag.message}",
                            str(resolved)) from exc
    return _normalize_yaml(data)


def validate_artifact(data: Dict[str, Any], schema_name: str,
                      path: str | Path, code: str) -> List[Finding]:
    schema_path = SCHEMA_DIR / schema_name
    if not schema_path.is_file():
        raise GovernedError(code, f"schema not found: {schema_path}",
                            str(path))
    try:
        diags = validate_schema(data, str(schema_path), str(path), code=code)
    except ModelError as exc:
        raise GovernedError(code, exc.diag.message, str(path)) from exc
    return [
        Finding(diag.code, diag.severity, diag.message, diag.path)
        for diag in diags
    ]


def load_architecture(path: str | Path) -> Dict[str, Any]:
    resolved = str(Path(path).expanduser().resolve())
    model = load_sidecar_file(resolved)
    placeholders = placeholder_count(model)
    if placeholders:
        raise GovernedError(
            "D4-G000",
            f"{resolved} still contains {placeholders} template placeholder(s)",
            resolved,
        )
    schema_diags = validate_schema(
        model, str(SCHEMA_DIR / ARCH_SCHEMA), resolved, code="D4-G000")
    errors = [diag for diag in schema_diags if diag.severity == "error"]
    if errors:
        raise GovernedError("D4-G000", errors[0].message, resolved)
    for diag in check_schema_version(model, resolved):
        if diag.severity == "error":
            raise GovernedError("D4-G000", diag.message, resolved)
    apply_defaults(model)
    model_diags = validate_model(model, resolved, allow_cross_system=True)
    errors = [diag for diag in model_diags if diag.severity == "error"]
    if errors:
        raise GovernedError("D4-G000", errors[0].message, resolved)
    return model


def collect_architecture(paths: Sequence[str]) -> ArchitectureContext:
    context = ArchitectureContext()
    for path in paths:
        resolved = str(Path(path).expanduser().resolve())
        model = load_architecture(resolved)
        context.models[resolved] = model
        entities = collect_entities(model)
        for relationship in model.get("system", {}).get("relationships", []) or []:
            entities[relationship["id"]] = dict(relationship, kind="REL")
        for entity_id, entity in entities.items():
            previous = context.owners.get(entity_id)
            if previous is not None and previous != resolved:
                context.findings.append(Finding(
                    "D4-G000", "warning",
                    f"{entity_id} appears in {previous} and {resolved}",
                    resolved, entity_id,
                ))
                continue
            context.entities[entity_id] = entity
            context.owners[entity_id] = resolved
    return context


def entity_kind(entity_id: str) -> str:
    for kind, pattern in ID_PATTERNS.items():
        if kind == "REL":
            continue
        if pattern.match(entity_id):
            return kind
    if ID_PATTERNS["REL"].match(entity_id):
        return "REL"
    return "?"


def discover_file(paths: Sequence[str], filename: str) -> Optional[Path]:
    candidates = {
        Path(path).expanduser().resolve().parent / filename
        for path in paths
    }
    existing = sorted(path for path in candidates if path.is_file())
    if not existing:
        return None
    if len(existing) > 1:
        joined = ", ".join(str(path) for path in existing)
        raise GovernedError(
            "D4-G000",
            f"multiple {filename} files found; pass the path explicitly: {joined}",
        )
    return existing[0]


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def findings_summary(findings: Iterable[Finding]) -> Dict[str, int]:
    summary = {"errors": 0, "warnings": 0}
    for finding in findings:
        if finding.severity == "error":
            summary["errors"] += 1
        else:
            summary["warnings"] += 1
    return summary


def print_findings(findings: Iterable[Finding], stream=None) -> None:
    stream = stream or sys.stderr
    for finding in findings:
        print(f"[{finding.code}] {finding.message}", file=stream)


def emit_json(payload: Dict[str, Any], out: Optional[str] = None) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        print(text, end="")
