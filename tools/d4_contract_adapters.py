"""Contract content adapters and basic compatibility checks (v1.5).

Parses JSON Schema, OpenAPI, AsyncAPI, and ODCS documents and reports basic
structural breaking changes. It is deliberately not a full semantic contract
linter: external $refs and every standard keyword are out of scope.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_governed import Finding, GovernedError  # noqa: E402

SUPPORTED_CONTENT_KINDS = {"json-schema", "openapi", "asyncapi", "odcs"}


@dataclass(frozen=True)
class ContractDocument:
    path: Path
    kind: str
    data: Dict[str, Any]
    title: str
    version: str


def _read(path: Path) -> Dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GovernedError("D4-G070", f"cannot read contract {path}: {exc}",
                            str(path)) from exc
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(text)
        else:
            data = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise GovernedError("D4-G070", f"cannot parse contract {path}: {exc}",
                            str(path)) from exc
    if not isinstance(data, dict):
        raise GovernedError("D4-G070", f"contract {path} must be a mapping",
                            str(path))
    return data


def load_document(path: str | Path, kind: str) -> ContractDocument:
    contract_path = Path(path).expanduser().resolve()
    data = _read(contract_path)
    title = ""
    version = ""
    if kind == "openapi":
        info = data.get("info") or {}
        title = str(info.get("title", ""))
        version = str(info.get("version", ""))
    elif kind == "asyncapi":
        info = data.get("info") or {}
        title = str(info.get("title", ""))
        version = str(info.get("version", ""))
    elif kind == "odcs":
        title = str(data.get("name", ""))
        version = str(data.get("version", ""))
    elif kind == "json-schema":
        title = str(data.get("title", ""))
        version = str(data.get("version", data.get("$id", "")))
    return ContractDocument(contract_path, kind, data, title, version)


def validate_content(document: ContractDocument) -> List[Finding]:
    findings: List[Finding] = []
    path = str(document.path)
    data = document.data
    if document.kind == "openapi":
        if not str(data.get("openapi", "")).startswith("3."):
            findings.append(Finding(
                "D4-G071", "error",
                f"{path}: expected an OpenAPI 3.x document",
                path, document.title,
            ))
        if not document.version:
            findings.append(Finding(
                "D4-G071", "error",
                f"{path}: OpenAPI info.version is missing",
                path, document.title,
            ))
    elif document.kind == "asyncapi":
        if not str(data.get("asyncapi", "")).startswith(("2.", "3.")):
            findings.append(Finding(
                "D4-G071", "error",
                f"{path}: expected an AsyncAPI 2.x/3.x document",
                path, document.title,
            ))
        if not document.version:
            findings.append(Finding(
                "D4-G071", "error",
                f"{path}: AsyncAPI info.version is missing",
                path, document.title,
            ))
    elif document.kind == "odcs":
        for field in ("apiVersion", "kind", "id", "name", "version"):
            if not data.get(field):
                findings.append(Finding(
                    "D4-G071", "error",
                    f"{path}: ODCS field {field!r} is missing",
                    path, document.title,
                ))
    elif document.kind == "json-schema":
        if "$schema" not in data and "type" not in data and "properties" not in data:
            findings.append(Finding(
                "D4-G071", "warning",
                f"{path}: JSON Schema has no $schema/type/properties",
                path, document.title,
            ))
    return findings


def _schema_findings(old: Dict[str, Any], new: Dict[str, Any],
                     prefix: str, path: str) -> List[Finding]:
    findings: List[Finding] = []
    old_props = old.get("properties") or {}
    new_props = new.get("properties") or {}
    if isinstance(old_props, dict) and isinstance(new_props, dict):
        for name in sorted(set(old_props) - set(new_props)):
            findings.append(Finding(
                "D4-G072", "error",
                f"{path}: property {prefix}{name} was removed",
                path, prefix + name,
            ))
        old_required = set(old.get("required") or [])
        new_required = set(new.get("required") or [])
        for name in sorted(new_required - old_required):
            findings.append(Finding(
                "D4-G072", "error",
                f"{path}: property {prefix}{name} became required",
                path, prefix + name,
            ))
        for name in sorted(set(old_props) & set(new_props)):
            old_prop = old_props[name] if isinstance(old_props[name], dict) else {}
            new_prop = new_props[name] if isinstance(new_props[name], dict) else {}
            old_type = old_prop.get("type")
            new_type = new_prop.get("type")
            if old_type and new_type and old_type != new_type:
                findings.append(Finding(
                    "D4-G072", "error",
                    f"{path}: property {prefix}{name} type changed "
                    f"{old_type!r} -> {new_type!r}",
                    path, prefix + name,
                ))
            old_enum = set(old_prop.get("enum") or [])
            new_enum = set(new_prop.get("enum") or [])
            if new_enum and not old_enum:
                findings.append(Finding(
                    "D4-G072", "error",
                    f"{path}: property {prefix}{name} gained an enum "
                    "constraint", path, prefix + name,
                ))
            elif old_enum and new_enum:
                for value in sorted(old_enum - new_enum, key=str):
                    findings.append(Finding(
                        "D4-G072", "error",
                        f"{path}: enum value {value!r} was removed from "
                        f"{prefix}{name}", path, prefix + name,
                    ))
            findings.extend(_schema_findings(
                old_prop, new_prop, f"{prefix}{name}.", path))
    return findings


def compatibility_findings(before: ContractDocument,
                           after: ContractDocument) -> List[Finding]:
    findings: List[Finding] = []
    path = str(after.path)
    if before.kind != after.kind:
        return [Finding(
            "D4-G073", "error",
            f"{path}: contract kind changed {before.kind!r} -> {after.kind!r}",
            path, before.title,
        )]
    if before.kind == "json-schema":
        findings.extend(_schema_findings(before.data, after.data, "", path))
    elif before.kind == "openapi":
        old_paths = before.data.get("paths") or {}
        new_paths = after.data.get("paths") or {}
        for route in sorted(set(old_paths) - set(new_paths)):
            findings.append(Finding(
                "D4-G074", "error",
                f"{path}: OpenAPI path {route} was removed", path, route,
            ))
        for route in sorted(set(old_paths) & set(new_paths)):
            old_methods = {
                key for key in old_paths[route]
                if key in {"get", "put", "post", "delete", "patch", "head",
                           "options", "trace"}
            }
            new_methods = {
                key for key in new_paths[route]
                if key in {"get", "put", "post", "delete", "patch", "head",
                           "options", "trace"}
            }
            for method in sorted(old_methods - new_methods):
                findings.append(Finding(
                    "D4-G074", "error",
                    f"{path}: OpenAPI {method.upper()} {route} was removed",
                    path, route,
                ))
    elif before.kind == "asyncapi":
        old_channels = before.data.get("channels") or {}
        new_channels = after.data.get("channels") or {}
        for channel in sorted(set(old_channels) - set(new_channels)):
            findings.append(Finding(
                "D4-G075", "error",
                f"{path}: AsyncAPI channel {channel} was removed", path,
                channel,
            ))
    elif before.kind == "odcs":
        old_schemas = {
            item.get("name"): item
            for item in before.data.get("schema", []) or []
            if isinstance(item, dict)
        }
        new_schemas = {
            item.get("name"): item
            for item in after.data.get("schema", []) or []
            if isinstance(item, dict)
        }
        for name in sorted(set(old_schemas) - set(new_schemas)):
            findings.append(Finding(
                "D4-G076", "error",
                f"{path}: ODCS schema {name} was removed", path, str(name),
            ))
        for name in sorted(set(old_schemas) & set(new_schemas)):
            old_props = {
                prop.get("name"): prop
                for prop in old_schemas[name].get("properties", []) or []
                if isinstance(prop, dict)
            }
            new_props = {
                prop.get("name"): prop
                for prop in new_schemas[name].get("properties", []) or []
                if isinstance(prop, dict)
            }
            for prop in sorted(set(old_props) - set(new_props)):
                findings.append(Finding(
                    "D4-G076", "error",
                    f"{path}: ODCS property {name}.{prop} was removed", path,
                    str(prop),
                ))
            for prop in sorted(set(new_props) - set(old_props)):
                if new_props[prop].get("required") is True:
                    findings.append(Finding(
                        "D4-G076", "error",
                        f"{path}: ODCS property {name}.{prop} became required",
                        path, str(prop),
                    ))
    else:
        findings.append(Finding(
            "D4-G077", "warning",
            f"{path}: content compatibility is not checked for kind "
            f"{before.kind!r}", path, before.title,
        ))
    return findings
