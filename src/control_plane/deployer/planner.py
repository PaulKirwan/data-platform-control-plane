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
            for asset in assets:
                if asset.get("kind") != "database":
                    raise ValidationError(
                        f"deployment adapter does not support asset kind "
                        f"{asset.get('kind')!r}",
                        details=[
                            {
                                "path": f"assets.{asset.get('id')}.kind",
                                "message": (
                                    "first deployment adapter only supports "
                                    "database assets"
                                ),
                            }
                        ],
                    )
            ordered = order_assets(assets)
            steps = []
            for index, asset in enumerate(ordered):
                asset_id = str(asset.get("id"))
                desired = canonical_state(desired_database_state(asset))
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
