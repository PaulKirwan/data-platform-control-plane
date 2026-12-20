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
from typing import Any, Iterable, Mapping, Sequence

from ..core.errors import ValidationError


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
            f"stream retention {value!r} must look like '7 days', '24 hours' or '15 minutes'"
        )
    amount = int(match.group(1))
    unit = match.group(2).lower()
    factor = _RETENTION_FACTORS_MS.get(unit)
    if factor is None or amount <= 0:
        raise ValidationError(f"stream retention {value!r} is invalid")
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
                raise ValidationError(
                    f"asset {asset_id!r} links to unknown asset {target!r}",
                    details=[
                        {
                            "path": f"assets.{asset_id}.links",
                            "message": f"link target {target!r} not found",
                        }
                    ],
                )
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
                                    "supported asset kinds are database and "
                                    "stream"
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
        }
