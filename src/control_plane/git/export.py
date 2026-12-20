"""Export a project's current governed desired state as a project manifest.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-GITPROPOSALS
# @arch-rel: REL-API-FORGE-01
# @arch-rel: REL-API-DATAPLATFORM-03
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Mapping

import yaml


def _canonical(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _canonical(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    return value


def canonical_hash(value: Any) -> str:
    payload = json.dumps(
        _canonical(value), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def export_project_manifest(repository: Any, project: Mapping[str, Any]) -> dict[str, Any]:
    workspaces_out: list[dict[str, Any]] = []
    for workspace in repository.list_workspaces(project["id"]):
        assets_out: list[dict[str, Any]] = []
        for record in repository.list_assets(workspace["id"]):
            asset: dict[str, Any] = {}
            for key in (
                "id",
                "name",
                "description",
                "kind",
                "owner",
                "classification",
                "freshnessSla",
                "schemaVersion",
                "contract",
                "projectProfile",
                "servicePrincipal",
                "configuration",
                "trust",
            ):
                if record.get(key) is not None:
                    asset[key] = record[key]
            asset["workspaceId"] = workspace["name"]
            asset["links"] = list(record.get("links") or [])
            assets_out.append(asset)
        workspace_out: dict[str, Any] = {
            "name": workspace["name"],
            "environment": workspace["environment"],
            "assets": assets_out,
        }
        if workspace.get("deploymentTargetId"):
            workspace_out["deploymentTarget"] = workspace["deploymentTargetId"]
        workspaces_out.append(workspace_out)
    metadata: dict[str, Any] = {
        "name": project["name"],
        "owner": project["owner"],
    }
    if project.get("description"):
        metadata["description"] = project["description"]
    spec: dict[str, Any] = {
        "projectProfile": project["projectProfile"],
        "workspaces": workspaces_out,
    }
    if project.get("deliveryMode"):
        spec["deliveryMode"] = project["deliveryMode"]
    return {
        "apiVersion": "control-plane.data-platform/v1alpha1",
        "kind": "Project",
        "metadata": metadata,
        "spec": spec,
    }


def dump_manifest_yaml(manifest: Mapping[str, Any]) -> str:
    return yaml.safe_dump(copy.deepcopy(dict(manifest)), sort_keys=False)
