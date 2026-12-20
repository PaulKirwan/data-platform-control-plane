# @arch-rel: REL-DEPLOYER-DEPLOYER-01
"""Deterministic deployment planner and dependency ordering.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PLANNER
# @arch-rel: REL-DEPLOYER-DB-02, REL-DEPLOYER-DEPLOYER-01

Builds deterministic, reviewable plan steps by diffing desired asset state
against observed adapter state in topological dependency order. The plan hash
covers workspace, action and ordered steps so identical inputs produce the same
hash and changed desired/observed state changes it.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import shlex
from typing import Any, Iterable, Mapping, Sequence

from ...core.errors import ValidationError


def _canonical(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _canonical(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    return value


def canonical_state(state: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if state is None:
        return None
    result = _canonical(state)
    assert isinstance(result, dict)
    if "grants" in result and isinstance(result["grants"], Mapping):
        result["grants"] = {
            str(principal): sorted(str(item) for item in privileges)
            for principal, privileges in sorted(result["grants"].items())
        }
    if "properties" in result and isinstance(result["properties"], Mapping):
        result["properties"] = {
            str(key): result["properties"][key]
            for key in sorted(result["properties"])
        }
    return result


def desired_database_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    for field in ("catalog", "schema", "table"):
        if not isinstance(config.get(field), str) or not config[field]:
            raise ValidationError(
                f"database asset {asset.get('id')!r} is missing configuration.{field}",
                details=[
                    {
                        "path": f"assets.{asset.get('id')}.configuration.{field}",
                        "message": f"configuration.{field} is required",
                    }
                ],
            )
    properties: dict[str, Any] = {
        "control_plane.owner": asset.get("owner"),
        "control_plane.classification": asset.get("classification"),
        "control_plane.contract": asset.get("contract"),
        "control_plane.schema_version": asset.get("schemaVersion"),
        "control_plane.service_principal": asset.get("servicePrincipal"),
        "control_plane.format": config.get("format", "iceberg"),
    }
    if config.get("properties"):
        properties.update(dict(config["properties"]))
    service_principal = str(asset.get("servicePrincipal", ""))
    return {
        "catalog": str(config["catalog"]),
        "schema": str(config["schema"]),
        "table": str(config["table"]),
        "owner": asset.get("owner"),
        "location": config.get("location"),
        "properties": properties,
        "grants": {service_principal: ["SELECT"]},
    }


_RETENTION_RE = re.compile(
    r"^\s*(\d+)\s*(ms|milliseconds?|s|seconds?|m|minutes?|h|hours?|d|days?)\s*$",
    re.IGNORECASE,
)
_RETENTION_FACTORS_MS = {
    "ms": 1,
    "millisecond": 1,
    "milliseconds": 1,
    "s": 1000,
    "second": 1000,
    "seconds": 1000,
    "m": 60_000,
    "minute": 60_000,
    "minutes": 60_000,
    "h": 3_600_000,
    "hour": 3_600_000,
    "hours": 3_600_000,
    "d": 86_400_000,
    "day": 86_400_000,
    "days": 86_400_000,
}


def parse_retention_ms(value: Any) -> int:
    if not isinstance(value, str):
        raise ValidationError("stream retention must be a duration string")
    match = _RETENTION_RE.fullmatch(value)
    if match is None:
        raise ValidationError(
            f"retention {value!r} must look like '7 days', '24 hours' or '15 minutes'"
        )
    amount = int(match.group(1))
    unit = match.group(2).lower()
    factor = _RETENTION_FACTORS_MS.get(unit)
    if factor is None or amount <= 0:
        raise ValidationError(f"retention {value!r} is invalid")
    return amount * factor


def stream_schema_subject(asset: Mapping[str, Any]) -> str:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"stream asset {asset.get('id')!r} configuration must be an object"
        )
    subject = config.get("schemaSubject")
    if isinstance(subject, str) and subject.strip():
        return subject.strip()
    topic = config.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        raise ValidationError(
            f"stream asset {asset.get('id')!r} is missing configuration.topic",
            details=[
                {
                    "path": f"assets.{asset.get('id')}.configuration.topic",
                    "message": "configuration.topic is required",
                }
            ],
        )
    return f"{topic.strip()}-value"


def desired_stream_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"stream asset {asset.get('id')!r} configuration must be an object"
        )
    topic = config.get("topic")
    if not isinstance(topic, str) or not topic.strip():
        raise ValidationError(
            f"stream asset {asset.get('id')!r} is missing configuration.topic",
            details=[
                {
                    "path": f"assets.{asset.get('id')}.configuration.topic",
                    "message": "configuration.topic is required",
                }
            ],
        )
    topic = topic.strip()
    retention_ms = parse_retention_ms(config.get("retention"))
    partitions = config.get("partitions", 1)
    if isinstance(partitions, bool) or not isinstance(partitions, int):
        raise ValidationError(
            f"stream asset {asset.get('id')!r} configuration.partitions must be an integer"
        )
    if partitions < 1 or partitions > 1000:
        raise ValidationError(
            f"stream asset {asset.get('id')!r} configuration.partitions must be between 1 and 1000"
        )
    cleanup_policy = str(config.get("cleanupPolicy", "delete"))
    if cleanup_policy not in ("delete", "compact", "compact,delete"):
        raise ValidationError(
            f"stream asset {asset.get('id')!r} has unsupported cleanupPolicy {cleanup_policy!r}"
        )
    compatibility = str(config.get("schemaCompatibility", "BACKWARD"))
    if compatibility not in ("BACKWARD", "FULL", "NONE"):
        raise ValidationError(
            f"stream asset {asset.get('id')!r} has unsupported schemaCompatibility {compatibility!r}"
        )
    subject = stream_schema_subject(asset)
    schema_override = config.get("schema")
    draft07 = "http://json-schema.org/draft-07/schema#"
    if schema_override is not None:
        if not isinstance(schema_override, Mapping):
            raise ValidationError(
                f"stream asset {asset.get('id')!r} configuration.schema must be an object"
            )
        schema_content = copy.deepcopy(dict(schema_override))
        declared = schema_content.get("$schema")
        if declared is None:
            schema_content["$schema"] = draft07
        elif declared not in (
            "http://json-schema.org/draft-07/schema#",
            "https://json-schema.org/draft-07/schema#",
        ):
            raise ValidationError(
                f"stream asset {asset.get('id')!r} configuration.schema must "
                "declare JSON Schema draft-07 for Apicurio compatibility checks",
                details=[
                    {
                        "path": f"assets.{asset.get('id')}.configuration.schema.$schema",
                        "message": (
                            "Apicurio 2.6 compatibility checks require "
                            "http://json-schema.org/draft-07/schema#"
                        ),
                    }
                ],
            )
        schema_content["$schema"] = draft07
        schema_content.setdefault(
            "$id",
            f"https://data-platform.local/schemas/{subject}.json",
        )
    else:
        schema_content = {
            "$schema": draft07,
            "$id": f"https://data-platform.local/schemas/{subject}.json",
            "title": asset.get("name") or subject,
            "description": (
                f"Governed event contract {asset.get('contract')} for "
                f"{asset.get('id')}"
            ),
            "type": "object",
            "additionalProperties": True,
            "required": [
                "eventId",
                "assetId",
                "schemaVersion",
                "occurredAt",
                "payload",
            ],
            "properties": {
                "eventId": {"type": "string", "minLength": 1},
                "assetId": {"const": asset.get("id")},
                "schemaVersion": {"const": asset.get("schemaVersion")},
                "occurredAt": {"type": "string", "format": "date-time"},
                "payload": {"type": "object"},
            },
        }
    labels = sorted(
        [
            "control-plane",
            f"classification:{asset.get('classification')}",
            f"contract:{asset.get('contract')}",
            f"owner:{asset.get('owner')}",
            f"project-profile:{asset.get('projectProfile')}",
            f"service-principal:{asset.get('servicePrincipal')}",
        ]
    )
    return {
        "topic": {
            "name": topic,
            "partitions": partitions,
            "retentionMs": retention_ms,
            "cleanupPolicy": cleanup_policy,
        },
        "schema": {
            "subject": subject,
            "type": "JSON",
            "compatibility": compatibility,
            "content": schema_content,
            "name": asset.get("name") or subject,
            "description": (
                f"Governed stream contract {asset.get('contract')} for "
                f"{asset.get('id')} (owner {asset.get('owner')}, "
                f"classification {asset.get('classification')})"
            ),
            "labels": labels,
        },
    }


_CLASSIFICATION_VALUES = ("public", "internal", "confidential", "restricted")


def desired_logging_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration must be an object"
        )
    dataset = config.get("dataset")
    if not isinstance(dataset, str) or not dataset.startswith("platform."):
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration.dataset must "
            "map to platform.<signal>",
            details=[
                {
                    "path": f"assets.{asset.get('id')}.configuration.dataset",
                    "message": "dataset must start with platform.",
                }
            ],
        )
    signal = dataset[len("platform.") :]
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,100}", signal) is None:
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration.dataset "
            "signal must use lower-case letters, digits, '_' or '-'",
            details=[
                {
                    "path": f"assets.{asset.get('id')}.configuration.dataset",
                    "message": "invalid platform.<signal> dataset",
                }
            ],
        )
    retention = config.get("retention")
    retention_ms = parse_retention_ms(retention)
    redaction_policy = str(config.get("redactionPolicy", "standard")).strip()
    if not redaction_policy or len(redaction_policy) > 200:
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration.redactionPolicy is invalid"
        )
    raw_filter = config.get("classificationFilter")
    if raw_filter is None:
        raw_filter = [str(asset.get("classification") or "internal")]
    if not isinstance(raw_filter, list) or not raw_filter:
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration.classificationFilter "
            "must be a non-empty array"
        )
    classification_filter = sorted({str(item) for item in raw_filter})
    if any(item not in _CLASSIFICATION_VALUES for item in classification_filter):
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration.classificationFilter "
            "contains an unknown classification"
        )
    trust = asset.get("trust") if isinstance(asset.get("trust"), Mapping) else {}
    observability = (
        trust.get("observability")
        if isinstance(trust.get("observability"), Mapping)
        else {}
    )
    alert_route = str(
        config.get("alertRoute")
        or observability.get("alertRoute")
        or "platform-alerts"
    ).strip()
    if not alert_route or len(alert_route) > 200:
        raise ValidationError(
            f"logging asset {asset.get('id')!r} configuration.alertRoute is invalid"
        )
    topic = f"telemetry.live.{signal}"
    table = f"obs.{signal}"
    uid = "cp-log-" + hashlib.sha256(dataset.encode("utf-8")).hexdigest()[:16]
    title = f"{asset.get('name')} - {dataset}"
    filters_text = ", ".join(classification_filter)
    description = (
        f"Governed logging sink for {dataset} ({asset.get('contract')}); "
        f"retention {retention}, redaction {redaction_policy}, alert route {alert_route}"
    )
    tags = sorted(
        [
            "control-plane",
            "logging",
            f"dataset:{dataset}",
            f"table:{table}",
            f"owner:{asset.get('owner')}",
            f"classification:{asset.get('classification')}",
            f"contract:{asset.get('contract')}",
            f"project-profile:{asset.get('projectProfile')}",
            f"service-principal:{asset.get('servicePrincipal')}",
            f"alert-route:{alert_route}",
        ]
    )
    content = "\n".join(
        [
            "## Governed logging sink",
            "",
            f"- Dataset: `{dataset}`",
            f"- OTel telemetry topic: `{topic}`",
            f"- Observability table: `{table}`",
            f"- Retention: `{retention}` (`{retention_ms}` ms)",
            f"- Redaction policy: `{redaction_policy}`",
            f"- Classification filter: `{filters_text}`",
            f"- Alert route: `{alert_route}`",
            f"- Owner: `{asset.get('owner')}`",
            f"- Classification: `{asset.get('classification')}`",
            f"- Contract: `{asset.get('contract')}`",
            f"- Schema version: `{asset.get('schemaVersion')}`",
            f"- Project profile: `{asset.get('projectProfile')}`",
            f"- Service principal: `{asset.get('servicePrincipal')}`",
        ]
    )
    dashboard = {
        "uid": uid,
        "title": title,
        "description": description,
        "tags": tags,
        "folderTitle": "Platform",
        "schemaVersion": 39,
        "panels": [
            {
                "id": 1,
                "type": "text",
                "title": "Governed logging sink",
                "gridPos": {"h": 12, "w": 24, "x": 0, "y": 0},
                "options": {"mode": "markdown", "content": content},
            }
        ],
    }
    return {
        "topic": {
            "name": topic,
            "retentionMs": retention_ms,
            "cleanupPolicy": "delete",
        },
        "observabilityTable": table,
        "dashboard": dashboard,
    }


_REPORT_VISUALS = {
    "stat": "stat",
    "table": "table",
    "bar": "barchart",
    "line": "timeseries",
    "timeseries": "timeseries",
    "pie": "piechart",
    "gauge": "gauge",
}
_REPORT_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_REPORT_DATASET_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
_REPORT_FILTER_VALUE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*=\s*[A-Za-z0-9 _./:-]+$")
_REPORT_FILTER_LABEL_RE = re.compile(r"^[A-Za-z0-9 _.-]+$")
_FORBIDDEN_LAYER_RE = re.compile(r"(^|[._-])(bronze|silver)([._-]|$)")
_FORBIDDEN_SQL_RE = re.compile(r"(;|--|/\*|\*/|\r|\n)")


def _report_error(asset_id: Any, field: str, message: str) -> ValidationError:
    return ValidationError(
        f"report asset {asset_id!r} {message}",
        details=[
            {
                "path": f"assets.{asset_id}.configuration.{field}",
                "message": message,
            }
        ],
    )


def _report_string_list(
    config: Mapping[str, Any],
    field: str,
    asset_id: Any,
    *,
    identifier: bool = False,
    max_items: int = 50,
    max_length: int = 120,
) -> list[str]:
    raw = config.get(field)
    if raw is None:
        return []
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        raise _report_error(
            asset_id, field, f"configuration.{field} must be an array of strings"
        )
    if len(raw) > max_items:
        raise _report_error(
            asset_id, field, f"configuration.{field} allows at most {max_items} entries"
        )
    values: list[str] = []
    for item in raw:
        value = item.strip()
        if not value:
            raise _report_error(
                asset_id, field, f"configuration.{field} entries must be non-empty"
            )
        if len(value) > max_length:
            raise _report_error(
                asset_id, field, f"configuration.{field} entry is too long"
            )
        if identifier and _REPORT_IDENTIFIER_RE.fullmatch(value) is None:
            raise _report_error(
                asset_id,
                field,
                f"configuration.{field} entry {value!r} is not a safe identifier",
            )
        values.append(value)
    return values


def _report_filters(config: Mapping[str, Any], asset_id: Any) -> list[str]:
    values = _report_string_list(
        config, "filters", asset_id, max_items=50, max_length=120
    )
    for value in values:
        if (
            _FORBIDDEN_SQL_RE.search(value)
            or (
                _REPORT_FILTER_VALUE_RE.fullmatch(value) is None
                and _REPORT_FILTER_LABEL_RE.fullmatch(value) is None
            )
        ):
            raise _report_error(
                asset_id,
                "filters",
                f"configuration.filters entry {value!r} is not a safe filter",
            )
    return values


def _report_panels(config: Mapping[str, Any], asset_id: Any) -> list[dict[str, Any]]:
    raw = config.get("panels")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise _report_error(
            asset_id, "panels", "configuration.panels must be an array of objects"
        )
    if len(raw) > 30:
        raise _report_error(
            asset_id, "panels", "configuration.panels allows at most 30 entries"
        )
    panels: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise _report_error(
                asset_id, "panels", "configuration.panels entries must be objects"
            )
        title = item.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 120:
            raise _report_error(
                asset_id, "panels", "configuration.panels entries require a title"
            )
        visual = str(item.get("visual", "table"))
        if visual not in _REPORT_VISUALS:
            raise _report_error(
                asset_id,
                "panels",
                f"configuration.panels visual {visual!r} is not supported",
            )
        panel: dict[str, Any] = {"title": title.strip(), "visual": visual}
        for field in ("metric", "dimension"):
            value = item.get(field)
            if value is not None:
                if not isinstance(value, str) or _REPORT_IDENTIFIER_RE.fullmatch(value) is None:
                    raise _report_error(
                        asset_id,
                        "panels",
                        f"configuration.panels {field} {value!r} is not a safe identifier",
                    )
                panel[field] = value
        panel_filters_raw = item.get("filters")
        if panel_filters_raw is not None:
            panel["filters"] = _report_filters(
                {"filters": panel_filters_raw}, asset_id
            )
        query = item.get("query")
        if query is not None:
            if (
                not isinstance(query, str)
                or not query.strip()
                or len(query) > 4000
                or _FORBIDDEN_SQL_RE.search(query)
            ):
                raise _report_error(
                    asset_id, "panels", "configuration.panels query is invalid"
                )
            panel["query"] = query.strip()
        panels.append(panel)
    return panels


def _report_definition(
    asset: Mapping[str, Any], config: Mapping[str, Any]
) -> dict[str, Any]:
    asset_id = asset.get("id")
    semantic_model = config.get("semanticModel")
    if not isinstance(semantic_model, str) or not semantic_model.strip():
        raise ValidationError(
            f"report asset {asset_id!r} is missing configuration.semanticModel",
            details=[
                {
                    "path": f"assets.{asset_id}.configuration.semanticModel",
                    "message": "configuration.semanticModel is required",
                }
            ],
        )
    semantic_model = semantic_model.strip()
    if _REPORT_IDENTIFIER_RE.fullmatch(semantic_model) is None:
        raise _report_error(
            asset_id,
            "semanticModel",
            "configuration.semanticModel is not a safe identifier",
        )
    dataset_raw = config.get("dataset")
    dataset: str | None = None
    if dataset_raw is not None:
        if (
            not isinstance(dataset_raw, str)
            or not dataset_raw.strip()
            or len(dataset_raw) > 200
            or _REPORT_DATASET_RE.fullmatch(dataset_raw.strip()) is None
        ):
            raise _report_error(
                asset_id, "dataset", "configuration.dataset is invalid"
            )
        dataset = dataset_raw.strip()
        if _FORBIDDEN_LAYER_RE.search(dataset.lower()):
            raise _report_error(
                asset_id,
                "dataset",
                "report dataset must consume Gold data; Bronze and Silver datasets are not allowed",
            )
    refresh_schedule = config.get("refreshSchedule")
    if not isinstance(refresh_schedule, str) or not refresh_schedule.strip():
        raise ValidationError(
            f"report asset {asset_id!r} is missing configuration.refreshSchedule",
            details=[
                {
                    "path": f"assets.{asset_id}.configuration.refreshSchedule",
                    "message": "configuration.refreshSchedule is required",
                }
            ],
        )
    refresh_schedule = refresh_schedule.strip()
    report_format = str(config.get("format", "dashboard"))
    if report_format not in ("dashboard", "question", "export"):
        raise ValidationError(
            f"report asset {asset_id!r} has unsupported format {report_format!r}"
        )
    raw_audience = config.get("audience", "platform")
    if not isinstance(raw_audience, str) or not raw_audience.strip():
        raise ValidationError(
            f"report asset {asset_id!r} configuration.audience must be a non-empty string"
        )
    audience = raw_audience.strip()
    if len(audience) > 200:
        raise ValidationError(
            f"report asset {asset_id!r} configuration.audience is too long"
        )
    metrics = _report_string_list(config, "metrics", asset_id, identifier=True)
    dimensions = _report_string_list(config, "dimensions", asset_id, identifier=True)
    filters = _report_filters(config, asset_id)
    panels = _report_panels(config, asset_id)
    query = config.get("query")
    if query is not None:
        if not isinstance(query, str):
            raise _report_error(asset_id, "query", "configuration.query must be a string")
        query = query.strip()
        if len(query) > 4000 or _FORBIDDEN_SQL_RE.search(query):
            raise _report_error(asset_id, "query", "configuration.query is invalid")
    return {
        "semantic_model": semantic_model,
        "dataset": dataset,
        "refresh_schedule": refresh_schedule,
        "report_format": report_format,
        "audience": audience,
        "metrics": metrics,
        "dimensions": dimensions,
        "filters": filters,
        "panels": panels,
        "query": query,
    }


def _report_refresh_interval(schedule: str) -> str:
    parts = schedule.split()
    if len(parts) != 5:
        return "1h"
    minute, hour = parts[0], parts[1]
    minute_match = re.fullmatch(r"\*/(\d+)", minute)
    if minute_match and 1 <= int(minute_match.group(1)) <= 30:
        return f"{minute_match.group(1)}m"
    if minute in ("*", "0") and hour == "*":
        return "1h"
    hour_match = re.fullmatch(r"\*/(\d+)", hour)
    if hour_match and 1 <= int(hour_match.group(1)) <= 12:
        return f"{hour_match.group(1)}h"
    if hour.isdigit() or hour == "*":
        return "1d"
    return "1h"


def _report_filter_parts(filter_value: str) -> tuple[str, str, str]:
    if "=" in filter_value:
        key, value = (part.strip() for part in filter_value.split("=", 1))
        if _REPORT_IDENTIFIER_RE.fullmatch(key) is None:
            raise ValidationError(f"filter {filter_value!r} has an unsafe key")
        return key, key, value
    slug = re.sub(r"[^a-z0-9]+", "_", filter_value.lower()).strip("_")
    if not slug or _REPORT_IDENTIFIER_RE.fullmatch(slug) is None:
        raise ValidationError(f"filter {filter_value!r} is invalid")
    return slug, filter_value, ""


def _report_sql_filters(filters: Sequence[str]) -> str:
    clauses: list[str] = []
    for item in filters:
        if "=" not in item:
            continue
        key, value = (part.strip() for part in item.split("=", 1))
        escaped = value.replace("'", "''")
        clauses.append(f"{key} = '{escaped}'")
    if not clauses:
        return ""
    return " WHERE " + " AND ".join(clauses)


def _report_cube_sql(
    semantic_model: str,
    metrics: Sequence[str],
    dimensions: Sequence[str],
    filters: Sequence[str],
) -> str:
    selects: list[str] = list(dimensions)
    selects.extend(
        f"MEASURE({semantic_model}.{metric}) AS {metric}" for metric in metrics
    )
    if not selects:
        selects = ["1"]
    sql = f"SELECT {', '.join(selects)} FROM {semantic_model}"
    sql += _report_sql_filters(filters)
    if dimensions:
        sql += " GROUP BY " + ", ".join(str(index) for index in range(1, len(dimensions) + 1))
    return sql


def _report_panel_sql(
    panel: Mapping[str, Any],
    semantic_model: str,
    metrics: Sequence[str],
    filters: Sequence[str],
) -> str:
    if isinstance(panel.get("query"), str):
        return str(panel["query"])
    metric = panel.get("metric")
    panel_metrics = [str(metric)] if metric else list(metrics[:1])
    dimension = panel.get("dimension")
    panel_dimensions = [str(dimension)] if dimension else []
    panel_filters = panel.get("filters")
    effective_filters = (
        list(panel_filters) if isinstance(panel_filters, list) else list(filters)
    )
    return _report_cube_sql(
        semantic_model, panel_metrics, panel_dimensions, effective_filters
    )


def desired_report_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"report asset {asset.get('id')!r} configuration must be an object"
        )
    definition = _report_definition(asset, config)
    semantic_model = definition["semantic_model"]
    dataset = definition["dataset"]
    refresh_schedule = definition["refresh_schedule"]
    report_format = definition["report_format"]
    audience = definition["audience"]
    metrics = definition["metrics"]
    dimensions = definition["dimensions"]
    filters = definition["filters"]
    panels = definition["panels"]
    query = definition["query"]
    if report_format == "question":
        if not query and (metrics or dimensions):
            query = _report_cube_sql(semantic_model, metrics, dimensions, filters)
        if not query:
            raise ValidationError(
                f"report asset {asset.get('id')!r} format=question requires "
                "configuration.query",
                details=[
                    {
                        "path": f"assets.{asset.get('id')}.configuration.query",
                        "message": "configuration.query is required for question reports",
                    }
                ],
            )
        name = f"{asset.get('name')} - {semantic_model}"
        extra = ""
        if metrics:
            extra += f"; metrics {', '.join(metrics)}"
        if dimensions:
            extra += f"; dimensions {', '.join(dimensions)}"
        if filters:
            extra += f"; filters {', '.join(filters)}"
        if dataset:
            extra += f"; dataset {dataset}"
        description = (
            f"Governed report question for {semantic_model} "
            f"({asset.get('contract')}); refresh {refresh_schedule}; "
            f"audience {audience}; owner {asset.get('owner')}; "
            f"classification {asset.get('classification')}; "
            f"service principal {asset.get('servicePrincipal')}; "
            f"schema version {asset.get('schemaVersion')}{extra}"
        )
        return {
            "format": "question",
            "resource": "metabase_card",
            "card": {
                "name": name,
                "description": description,
                "display": "table",
                "databaseName": "Cube semantic layer",
                "query": query,
            },
        }
    uid = "cp-report-" + hashlib.sha256(
        f"{asset.get('id')}:{semantic_model}".encode("utf-8")
    ).hexdigest()[:16]
    title = f"{asset.get('name')} - {semantic_model}"
    description = (
        f"Governed report for {semantic_model} ({asset.get('contract')}); "
        f"refresh {refresh_schedule}, format {report_format}, audience {audience}"
    )
    if dataset:
        description += f", dataset {dataset}"
    tag_values = [
        "control-plane",
        "report",
        f"semantic-model:{semantic_model}",
        f"format:{report_format}",
        f"audience:{audience}",
        f"owner:{asset.get('owner')}",
        f"classification:{asset.get('classification')}",
        f"contract:{asset.get('contract')}",
        f"project-profile:{asset.get('projectProfile')}",
        f"service-principal:{asset.get('servicePrincipal')}",
    ]
    if dataset:
        tag_values.append(f"dataset:{dataset}")
    tag_values.extend(f"metric:{metric}" for metric in metrics)
    tag_values.extend(f"dimension:{dimension}" for dimension in dimensions)
    for item in filters:
        slug, _label, _value = _report_filter_parts(item)
        tag_values.append(f"filter:{slug}")
    tags = sorted(set(tag_values))
    content_lines = [
        "## Governed report",
        "",
        f"- Semantic model: `{semantic_model}`",
        f"- Refresh schedule: `{refresh_schedule}`",
        f"- Format: `{report_format}`",
        f"- Audience: `{audience}`",
        f"- Owner: `{asset.get('owner')}`",
        f"- Classification: `{asset.get('classification')}`",
        f"- Contract: `{asset.get('contract')}`",
        f"- Schema version: `{asset.get('schemaVersion')}`",
        f"- Project profile: `{asset.get('projectProfile')}`",
        f"- Service principal: `{asset.get('servicePrincipal')}`",
    ]
    if dataset:
        content_lines.append(f"- Dataset: `{dataset}`")
    if metrics:
        content_lines.append(f"- Metrics: `{', '.join(metrics)}`")
    if dimensions:
        content_lines.append(f"- Dimensions: `{', '.join(dimensions)}`")
    if filters:
        content_lines.append(f"- Filters: `{', '.join(filters)}`")
    content = "\n".join(content_lines)
    grafana_panels: list[dict[str, Any]] = [
        {
            "id": 1,
            "type": "text",
            "title": "Governed report",
            "gridPos": {"h": 6, "w": 24, "x": 0, "y": 0},
            "options": {"mode": "markdown", "content": content},
        }
    ]
    effective_panels = panels
    if not effective_panels:
        effective_panels = [
            {"title": metric, "visual": "stat", "metric": metric}
            for metric in metrics
        ]
        if not effective_panels and dimensions:
            effective_panels = [
                {"title": dimension, "visual": "table", "dimension": dimension}
                for dimension in dimensions[:1]
            ]
    for index, panel in enumerate(effective_panels):
        panel_sql = _report_panel_sql(panel, semantic_model, metrics, filters)
        grafana_panels.append(
            {
                "id": index + 2,
                "type": _REPORT_VISUALS[panel["visual"]],
                "title": panel["title"],
                "datasource": {"type": "postgres", "uid": "cube-sql"},
                "targets": [
                    {
                        "refId": "A",
                        "rawSql": panel_sql,
                        "format": "table",
                        "rawQuery": True,
                    }
                ],
                "gridPos": {
                    "h": 7,
                    "w": 12,
                    "x": (index % 2) * 12,
                    "y": 6 + (index // 2) * 7,
                },
            }
        )
    templating: list[dict[str, Any]] = []
    seen_variables: set[str] = set()
    for item in filters:
        slug, label, value = _report_filter_parts(item)
        if slug in seen_variables:
            continue
        seen_variables.add(slug)
        templating.append(
            {
                "name": slug,
                "label": label,
                "type": "textbox",
                "query": value,
                "options": [],
                "current": {"selected": False, "text": value, "value": value},
            }
        )
    return {
        "format": report_format,
        "resource": "grafana_dashboard",
        "dashboard": {
            "uid": uid,
            "title": title,
            "description": description,
            "tags": tags,
            "folderTitle": "Platform",
            "schemaVersion": 39,
            "refresh": _report_refresh_interval(refresh_schedule),
            "templating": {"list": templating},
            "panels": grafana_panels,
        },
    }


def report_definition_preview(asset: Mapping[str, Any]) -> dict[str, Any]:
    state = desired_report_state(asset)
    config = asset.get("configuration") or {}
    assert isinstance(config, Mapping)
    definition = _report_definition(asset, config)
    semantic_model = definition["semantic_model"]
    report_format = definition["report_format"]
    if state["resource"] == "metabase_card":
        card = state["card"]
        query_preview = [{"title": str(card["name"]), "query": str(card["query"])}]
    else:
        query_preview = [
            {
                "title": str(panel["title"]),
                "query": str(panel["targets"][0]["rawSql"]),
            }
            for panel in state["dashboard"]["panels"]
            if panel.get("targets")
        ]
    panel_count = len(definition["panels"]) or len(query_preview)
    return {
        "valid": True,
        "format": report_format,
        "resource": state["resource"],
        "semanticModel": semantic_model,
        "dataset": definition["dataset"] or semantic_model,
        "refreshSchedule": definition["refresh_schedule"],
        "refreshInterval": _report_refresh_interval(definition["refresh_schedule"]),
        "metrics": definition["metrics"],
        "dimensions": definition["dimensions"],
        "filters": definition["filters"],
        "panelCount": panel_count,
        "queryPreview": query_preview,
        "message": "Report definition is valid and ready for deployment.",
    }


def desired_web_interface_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"web_interface asset {asset.get('id')!r} configuration must be an object"
        )
    route = config.get("route")
    if (
        not isinstance(route, str)
        or not route.startswith("/")
        or len(route) > 200
        or re.fullmatch(r"/[A-Za-z0-9_./-]*", route) is None
    ):
        raise ValidationError(
            f"web_interface asset {asset.get('id')!r} configuration.route is invalid"
        )
    auth_profile = config.get("authProfile")
    if not isinstance(auth_profile, str) or not auth_profile.strip():
        raise ValidationError(
            f"web_interface asset {asset.get('id')!r} is missing configuration.authProfile"
        )
    auth_profile = auth_profile.strip()
    if len(auth_profile) > 100:
        raise ValidationError(
            f"web_interface asset {asset.get('id')!r} configuration.authProfile is too long"
        )
    framework = str(config.get("framework", "static-esm"))
    if framework not in ("static-esm", "react"):
        raise ValidationError(
            f"web_interface asset {asset.get('id')!r} has unsupported framework {framework!r}"
        )
    source_path = config.get("sourcePath")
    if source_path is not None:
        if (
            not isinstance(source_path, str)
            or not source_path
            or source_path.startswith("/")
            or ".." in source_path
            or re.fullmatch(r"[A-Za-z0-9._/-]+", source_path) is None
            or len(source_path) > 300
        ):
            raise ValidationError(
                f"web_interface asset {asset.get('id')!r} configuration.sourcePath is invalid"
            )
    public = auth_profile.lower() in ("public", "anonymous")
    bucket = "cp-web-" + hashlib.sha256(
        str(asset.get("id")).encode("utf-8")
    ).hexdigest()[:12]
    manifest = {
        "assetId": asset.get("id"),
        "kind": "web_interface",
        "name": asset.get("name"),
        "route": route,
        "authProfile": auth_profile,
        "framework": framework,
        "sourcePath": source_path,
        "owner": asset.get("owner"),
        "classification": asset.get("classification"),
        "contract": asset.get("contract"),
        "schemaVersion": asset.get("schemaVersion"),
        "projectProfile": asset.get("projectProfile"),
        "servicePrincipal": asset.get("servicePrincipal"),
    }
    return {
        "resource": "supabase_bucket",
        "bucket": {"name": bucket, "public": public},
        "object": {"key": "control-plane.json", "content": manifest},
    }


def _string_list(value: Any, field: str, asset_id: str, *, unique: bool = False) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ValidationError(
            f"asset {asset_id!r} {field} must be an array of non-empty strings"
        )
    items = [item.strip() for item in value]
    return sorted(set(items)) if unique else items


def desired_pipeline_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"pipeline asset {asset.get('id')!r} configuration must be an object"
        )
    asset_id = str(asset.get("id"))
    orchestrator = str(config.get("orchestrator", ""))
    if orchestrator != "dagster":
        raise ValidationError(
            f"pipeline asset {asset_id!r} only supports orchestrator 'dagster'"
        )
    job = config.get("job")
    if not isinstance(job, str) or not job.strip():
        raise ValidationError(
            f"pipeline asset {asset_id!r} is missing configuration.job"
        )
    job = job.strip()
    if re.fullmatch(r"[A-Za-z0-9_.-]{2,160}", job) is None:
        raise ValidationError(f"pipeline asset {asset_id!r} job name is invalid")
    schedule = config.get("schedule")
    if not isinstance(schedule, str) or not schedule.strip():
        raise ValidationError(
            f"pipeline asset {asset_id!r} is missing configuration.schedule"
        )
    schedule = schedule.strip()
    if not schedule.startswith("@") and len(schedule.split()) != 5:
        raise ValidationError(
            f"pipeline asset {asset_id!r} schedule {schedule!r} must be a cron expression or @macro"
        )
    engine = str(config.get("engine", "spark"))
    if engine not in ("spark", "flink"):
        raise ValidationError(
            f"pipeline asset {asset_id!r} has unsupported engine {engine!r}"
        )
    inputs = _string_list(config.get("inputs"), "configuration.inputs", asset_id, unique=True)
    outputs = _string_list(config.get("outputs"), "configuration.outputs", asset_id, unique=True)
    bucket = "cp-pipe-" + hashlib.sha256(
        asset_id.encode("utf-8")
    ).hexdigest()[:12]
    manifest = {
        "assetId": asset_id,
        "kind": "pipeline",
        "name": asset.get("name"),
        "orchestrator": orchestrator,
        "job": job,
        "schedule": schedule,
        "engine": engine,
        "inputs": inputs,
        "outputs": outputs,
        "owner": asset.get("owner"),
        "classification": asset.get("classification"),
        "contract": asset.get("contract"),
        "schemaVersion": asset.get("schemaVersion"),
        "projectProfile": asset.get("projectProfile"),
        "servicePrincipal": asset.get("servicePrincipal"),
    }
    return {
        "resource": "supabase_bucket",
        "bucket": {"name": bucket, "public": False},
        "object": {"key": "control-plane.json", "content": manifest},
    }


def desired_component_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"component asset {asset.get('id')!r} configuration must be an object"
        )
    asset_id = str(asset.get("id"))
    runtime = str(config.get("runtime", ""))
    if runtime not in ("python", "container"):
        raise ValidationError(
            f"component asset {asset_id!r} has unsupported runtime {runtime!r}"
        )
    entrypoint = config.get("entrypoint")
    if not isinstance(entrypoint, str) or not entrypoint.strip():
        raise ValidationError(
            f"component asset {asset_id!r} is missing configuration.entrypoint"
        )
    entrypoint = entrypoint.strip()
    if len(entrypoint) > 300:
        raise ValidationError(
            f"component asset {asset_id!r} configuration.entrypoint is too long"
        )
    replicas = config.get("replicas", 1)
    if isinstance(replicas, bool) or not isinstance(replicas, int):
        raise ValidationError(
            f"component asset {asset_id!r} configuration.replicas must be an integer"
        )
    if replicas < 1 or replicas > 100:
        raise ValidationError(
            f"component asset {asset_id!r} configuration.replicas must be between 1 and 100"
        )
    if runtime == "container":
        image = config.get("image")
        if not isinstance(image, str) or not image.strip() or len(image) > 300:
            raise ValidationError(
                f"component asset {asset_id!r} container runtime requires configuration.image"
            )
        image = image.strip()
        command = shlex.split(entrypoint)
        if not command:
            raise ValidationError(
                f"component asset {asset_id!r} entrypoint produced an empty command"
            )
    else:
        image_value = config.get("image")
        if image_value is None:
            image = "data-platform/apps:latest"
        elif not isinstance(image_value, str) or not image_value.strip():
            raise ValidationError(
                f"component asset {asset_id!r} configuration.image is invalid"
            )
        else:
            image = image_value.strip()
        command = [
            "python",
            "-m",
            "uvicorn",
            entrypoint,
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
        ]
    labels = {
        "control-plane.asset-id": asset_id,
        "control-plane.asset-kind": "component",
        "control-plane.classification": str(asset.get("classification")),
        "control-plane.contract": str(asset.get("contract")),
        "control-plane.owner": str(asset.get("owner")),
        "control-plane.project-profile": str(asset.get("projectProfile")),
        "control-plane.runtime": runtime,
        "control-plane.schema-version": str(asset.get("schemaVersion")),
        "control-plane.service-principal": str(asset.get("servicePrincipal")),
    }
    return {
        "component": {
            "assetId": asset_id,
            "runtime": runtime,
            "image": image,
            "command": command,
            "replicas": replicas,
            "labels": labels,
            "running": True,
        }
    }


def desired_agent_tool_state(asset: Mapping[str, Any]) -> dict[str, Any]:
    config = asset.get("configuration") or {}
    if not isinstance(config, Mapping):
        raise ValidationError(
            f"agent_tool asset {asset.get('id')!r} configuration must be an object"
        )
    asset_id = str(asset.get("id"))
    tool_name = config.get("toolName")
    if (
        not isinstance(tool_name, str)
        or re.fullmatch(r"[a-z][a-z0-9_-]{2,62}", tool_name) is None
    ):
        raise ValidationError(
            f"agent_tool asset {asset_id!r} configuration.toolName is invalid"
        )
    if config.get("readOnly") is not True:
        raise ValidationError(
            f"agent_tool asset {asset_id!r} must be readOnly=true"
        )
    max_rows = config.get("maxRows")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 100000:
        raise ValidationError(
            f"agent_tool asset {asset_id!r} configuration.maxRows is invalid"
        )
    timeout_seconds = config.get("timeoutSeconds")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, int)
        or not 1 <= timeout_seconds <= 300
    ):
        raise ValidationError(
            f"agent_tool asset {asset_id!r} configuration.timeoutSeconds is invalid"
        )
    allowed_tables = config.get("allowedTables")
    if allowed_tables is None:
        allowed_tables = []
    if not isinstance(allowed_tables, list) or not all(
        isinstance(item, str) and item.strip() and len(item.strip()) <= 256
        for item in allowed_tables
    ):
        raise ValidationError(
            f"agent_tool asset {asset_id!r} configuration.allowedTables is invalid"
        )
    tables = sorted({item.strip() for item in allowed_tables})
    bucket = "cp-agent-" + hashlib.sha256(
        asset_id.encode("utf-8")
    ).hexdigest()[:12]
    manifest = {
        "assetId": asset_id,
        "kind": "agent_tool",
        "name": asset.get("name"),
        "toolName": tool_name,
        "readOnly": True,
        "maxRows": max_rows,
        "timeoutSeconds": timeout_seconds,
        "allowedTables": tables,
        "owner": asset.get("owner"),
        "classification": asset.get("classification"),
        "contract": asset.get("contract"),
        "schemaVersion": asset.get("schemaVersion"),
        "projectProfile": asset.get("projectProfile"),
        "servicePrincipal": asset.get("servicePrincipal"),
    }
    return {
        "resource": "supabase_bucket",
        "bucket": {"name": bucket, "public": False},
        "object": {"key": "control-plane.json", "content": manifest},
    }


def order_assets(assets: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_id = {str(item.get("id")): item for item in assets}
    if not by_id:
        return []
    adjacency: dict[str, set[str]] = {asset_id: set() for asset_id in by_id}
    indegree: dict[str, int] = {asset_id: 0 for asset_id in by_id}
    for asset in assets:
        asset_id = str(asset.get("id"))
        for link in asset.get("links") or []:
            if not isinstance(link, Mapping):
                continue
            target = str(link.get("targetAssetId", ""))
            if target not in by_id:
                # Cross-workspace links are validated and approved by the
                # metadata API; they are external dependencies for ordering.
                continue
            if target == asset_id:
                raise ValidationError(
                    f"asset {asset_id!r} cannot link to itself"
                )
            role = link.get("role")
            if role == "source":
                before, after = target, asset_id
            elif role == "destination":
                before, after = asset_id, target
            else:
                continue
            if after not in adjacency[before]:
                adjacency[before].add(after)
                indegree[after] += 1
    ready = sorted(asset_id for asset_id, degree in indegree.items() if degree == 0)
    ordered_ids: list[str] = []
    while ready:
        current = ready.pop(0)
        ordered_ids.append(current)
        for neighbour in sorted(adjacency[current]):
            indegree[neighbour] -= 1
            if indegree[neighbour] == 0:
                ready.append(neighbour)
        ready.sort()
    if len(ordered_ids) != len(by_id):
        raise ValidationError(
            "asset dependency cycle detected",
            details=[
                {
                    "path": "links",
                    "message": "workspace asset links form a dependency cycle",
                }
            ],
        )
    return [by_id[asset_id] for asset_id in ordered_ids]


def build_rollback_steps(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    reversible = [
        action
        for action in actions
        if action.get("status") == "succeeded"
    ]
    for action in reversed(reversible):
        before = canonical_state(action.get("beforeState"))
        after = canonical_state(action.get("afterState"))
        asset_id = str(action.get("assetId"))
        operation = "delete" if before is None else "rollback"
        steps.append(
            {
                "stepId": f"rollback-{len(steps):02d}-{asset_id}",
                "assetId": asset_id,
                "operation": operation,
                "beforeState": after,
                "afterState": before,
                "sourceStepId": action.get("stepId"),
            }
        )
    return steps


class DeterministicPlanner:
    def build_plan(
        self,
        *,
        workspace_id: str,
        assets: Sequence[Mapping[str, Any]],
        observations: Mapping[str, Mapping[str, Any] | None],
        action: str = "apply",
        rollback_steps: Sequence[Mapping[str, Any]] | None = None,
        gate_result: Mapping[str, Any] | None = None,
        target_id: str | None = None,
    ) -> dict[str, Any]:
        if action == "rollback":
            steps = [copy.deepcopy(dict(step)) for step in (rollback_steps or [])]
            summary = (
                f"rollback plan for {workspace_id}: {len(steps)} step(s)"
            )
        else:
            builders = {
                "database": desired_database_state,
                "stream": desired_stream_state,
                "logging": desired_logging_state,
                "report": desired_report_state,
                "web_interface": desired_web_interface_state,
                "pipeline": desired_pipeline_state,
                "component": desired_component_state,
                "agent_tool": desired_agent_tool_state,
            }
            for asset in assets:
                kind = str(asset.get("kind") or "")
                if kind not in builders:
                    raise ValidationError(
                        f"deployment adapter does not support asset kind "
                        f"{kind!r}",
                        details=[
                            {
                                "path": f"assets.{asset.get('id')}.kind",
                                "message": (
                                    "supported asset kinds are database, "
                                    "stream, logging, report, web_interface, "
                                    "pipeline, component and agent_tool"
                                ),
                            }
                        ],
                    )
            ordered = order_assets(assets)
            steps = []
            for index, asset in enumerate(ordered):
                asset_id = str(asset.get("id"))
                builder = builders[str(asset.get("kind"))]
                desired = canonical_state(builder(asset))
                observed = canonical_state(observations.get(asset_id))
                if observed is None:
                    operation = "create"
                elif observed == desired:
                    operation = "noop"
                else:
                    operation = "update"
                steps.append(
                    {
                        "stepId": f"step-{index:02d}-{asset_id}",
                        "assetId": asset_id,
                        "operation": operation,
                        "beforeState": observed,
                        "afterState": desired,
                    }
                )
            counts = {
                op: sum(1 for step in steps if step["operation"] == op)
                for op in ("create", "update", "noop")
            }
            summary = (
                f"{action} plan for {workspace_id}: {counts['create']} create, "
                f"{counts['update']} update, {counts['noop']} noop"
            )
        digest_source = json.dumps(
            {
                "workspaceId": workspace_id,
                "deploymentTargetId": target_id,
                "action": action,
                "steps": steps,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        plan_hash = hashlib.sha256(digest_source).hexdigest()
        return {
            "workspaceId": workspace_id,
            "action": action,
            "steps": steps,
            "planHash": plan_hash,
            "summary": summary,
            "gateResult": dict(gate_result or {}),
            "deploymentTargetId": target_id,
        }
