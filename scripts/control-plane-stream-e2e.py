#!/usr/bin/env python3
"""Live stream-adapter drill for Kafka topics and Apicurio schemas.

Runs two governed flows against the reference stack using local Dex users:
  1. Create/apply a stream asset, verify topic + artifact + rule + labels, then
     rollback and verify the adapter removed both resources.
  2. Re-create, update the stream asset (retention, cleanup policy, schema
     compatibility, payload schema, owner/name), apply, verify the update, then
     roll back and verify the prior stream state is restored before cleaning up
     the temporary resources.

Temporary project metadata and stream resources are removed afterwards.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import httpx

_E2E_PATH = Path(__file__).with_name("control-plane-e2e.py")
_spec = importlib.util.spec_from_file_location("control_plane_e2e", _E2E_PATH)
e2e = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(e2e)

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
from control_plane.delivery.deployer.adapters.stream import KafkaPythonAdmin  # noqa: E402

PROJECT = "control-plane-stream-e2e"
WORKSPACE = "production"
TOPIC = "cp-stream-e2e-orders"
SUBJECT = "cp-stream-e2e-orders-value"
DEPLOY_PRINCIPAL = "product-orders-deploy"
RUNTIME_PRINCIPAL = "product-orders-runtime"


def _delete_named_projects(api_url: str, token: str, names: set[str]) -> None:
    for project in e2e.api(api_url, "GET", "/api/v1/projects", token):
        if project.get("name") in names:
            e2e.http(
                "DELETE",
                f"{api_url}/api/v1/projects/{project['id']}",
                token=token,
            )


def _cleanup_stream(host_kafka: str, host_registry: str) -> None:
    admin = KafkaPythonAdmin(host_kafka, timeout=5.0)
    try:
        admin.delete_topic(TOPIC)
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass
    try:
        httpx.delete(
            f"{host_registry}/apis/registry/v2/groups/default/artifacts/{SUBJECT}",
            timeout=5.0,
        )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


def _registry_get(host_registry: str, suffix: str) -> Any:
    response = httpx.get(
        f"{host_registry}/apis/registry/v2/groups/default/artifacts{suffix}",
        timeout=10.0,
    )
    if response.status_code != 200:
        raise e2e.StepError(
            f"registry GET {suffix} failed with HTTP {response.status_code}"
        )
    return response.json()


def _registry_absent(host_registry: str, suffix: str) -> bool:
    response = httpx.get(
        f"{host_registry}/apis/registry/v2/groups/default/artifacts{suffix}",
        timeout=10.0,
    )
    return response.status_code == 404


def _stream_asset_payload(workspace_id: str) -> dict[str, Any]:
    asset = e2e.build_asset(
        asset_id="stream-orders",
        name="Orders Stream",
        workspace_id=workspace_id,
        owner="orders-team",
        contract="CONTRACT-ORDERS-STREAM",
        schema="unused",
        table="unused",
        catalog="platform",
        service_principal=RUNTIME_PRINCIPAL,
    )
    asset["kind"] = "stream"
    asset["description"] = "Governed orders stream asset"
    asset["configuration"] = {
        "topic": TOPIC,
        "retention": "7 days",
        "partitions": 3,
        "cleanupPolicy": "delete",
        "schemaSubject": SUBJECT,
        "schemaCompatibility": "BACKWARD",
    }
    return asset


def _setup_project(
    api_url: str, alice: str, project_name: str
) -> tuple[str, str, dict[str, Any]]:
    project = e2e.api(
        api_url,
        "POST",
        "/api/v1/projects",
        alice,
        {
            "name": project_name,
            "owner": "stream-e2e-team",
            "projectProfile": "viewer",
            "description": "Stage 6.1 stream adapter live drill",
        },
        expected={201},
    )
    project_id = str(project["id"])
    workspace = e2e.api(
        api_url,
        "POST",
        f"/api/v1/projects/{project_id}/workspaces",
        alice,
        {
            "name": WORKSPACE,
            "environment": "production",
            "logicalIsolation": True,
        },
        expected={201},
    )
    workspace_id = str(workspace["id"])
    for name, purpose, profile in (
        (DEPLOY_PRINCIPAL, "deploy", "deployer"),
        (RUNTIME_PRINCIPAL, "runtime", "runtime"),
    ):
        e2e.api(
            api_url,
            "POST",
            f"/api/v1/projects/{project_id}/service-principals",
            alice,
            {"name": name, "purpose": purpose, "projectProfile": profile},
            expected={201},
        )
    asset = _stream_asset_payload(workspace_id)
    e2e.api(
        api_url,
        "POST",
        f"/api/v1/workspaces/{workspace_id}/assets",
        alice,
        asset,
        expected={201},
    )
    now = e2e.iso_now()
    e2e.api(
        api_url,
        "POST",
        "/api/v1/trust/snapshots",
        alice,
        {
            "assetId": "stream-orders",
            "observedAt": now,
            "lastSuccessfulRun": now,
            "sourceSystem": "control-plane-stream-e2e",
            "qualityStatus": "passing",
            "healthStatus": "healthy",
            "runtimeUpstream": [],
        },
        expected={201},
    )
    return project_id, workspace_id, asset


def _request_and_apply(
    api_url: str,
    workspace_id: str,
    bob: str,
    carol: str,
    *,
    action: str,
    rationale: str,
    timeout: float,
) -> tuple[dict[str, Any], str]:
    requested = e2e.api(
        api_url,
        "POST",
        f"/api/v1/workspaces/{workspace_id}/deployments",
        bob,
        {"action": action, "rationale": rationale},
        expected={202},
    )
    deployment_id = str(requested["id"])
    awaiting = e2e.poll_deployment(
        api_url,
        deployment_id,
        bob,
        target_statuses={"awaiting_approval"},
        timeout=timeout,
        action=f"{action} approval wait",
    )
    plan = e2e.api(
        api_url,
        "GET",
        f"/api/v1/deployments/{deployment_id}/plan",
        bob,
    )
    e2e.find_and_complete_task(
        api_url,
        deployment_id,
        carol,
        decision="approve",
        rationale=rationale,
        timeout=timeout,
        expected_plan_hash=awaiting.get("planHash"),
    )
    final_status = "applied" if action == "apply" else "rolled_back"
    final = e2e.poll_deployment(
        api_url,
        deployment_id,
        bob,
        target_statuses={final_status},
        timeout=timeout,
        action=action,
    )
    assert final.get("planHash") == awaiting.get("planHash")
    return final, str(awaiting["planHash"])


def _update_asset(
    api_url: str,
    asset_id: str,
    alice: str,
    payload: dict[str, Any],
) -> None:
    current = e2e.api(api_url, "GET", f"/api/v1/assets/{asset_id}", alice)
    version = str(current.get("version", 1))
    request = urllib.request.Request(
        f"{api_url}/api/v1/assets/{asset_id}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {alice}",
            "If-Match": f'"{version}"',
        },
        method="PUT",
    )
    with urllib.request.urlopen(request, timeout=15.0) as response:
        if response.status not in (200, 201):
            raise e2e.StepError(f"asset update failed: HTTP {response.status}")


def main() -> int:
    api_url = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
    dex_url = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
    host_kafka = os.environ.get("KAFKA_HOST_BOOTSTRAP_SERVERS", "127.0.0.1:9094")
    host_registry = os.environ.get(
        "APICURIO_HOST_URL", "http://127.0.0.1:18081"
    )
    timeout = float(os.environ.get("STREAM_E2E_TIMEOUT", "120"))
    alice = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    bob = e2e.dex_password_token(dex_url, "bob@data-platform.local")
    carol = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    admin = KafkaPythonAdmin(host_kafka, timeout=5.0)
    created_projects: list[str] = []
    try:
        _delete_named_projects(api_url, alice, {PROJECT})
        _cleanup_stream(host_kafka, host_registry)

        # Flow 1: create, verify and roll back to removal.
        project_id, workspace_id, _asset = _setup_project(
            api_url, alice, PROJECT
        )
        created_projects.append(project_id)
        plan_deployment = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            bob,
            {"action": "plan", "rationale": "stream initial plan"},
            expected={202},
        )
        planned = e2e.poll_deployment(
            api_url,
            str(plan_deployment["id"]),
            bob,
            target_statuses={"planned"},
            timeout=timeout,
            action="stream plan",
        )
        plan = e2e.api(
            api_url,
            "GET",
            f"/api/v1/deployments/{plan_deployment['id']}/plan",
            bob,
        )
        step = next(
            item for item in plan["steps"] if item["assetId"] == "stream-orders"
        )
        assert step["operation"] == "create"
        assert step["afterState"]["topic"]["retentionMs"] == 604_800_000
        assert step["afterState"]["schema"]["subject"] == SUBJECT
        (applied_id, _plan_hash) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve stream create",
            timeout=timeout,
        )
        observed_topic = admin.observe_topic(TOPIC)
        assert observed_topic == {
            "partitions": 3,
            "retentionMs": 604_800_000,
            "cleanupPolicy": "delete",
        }, observed_topic
        meta = _registry_get(host_registry, f"/{SUBJECT}/meta")
        assert meta["name"] == "Orders Stream"
        assert "owner:orders-team" in meta["labels"]
        assert "contract:CONTRACT-ORDERS-STREAM" in meta["labels"]
        assert "classification:internal" in meta["labels"]
        content = _registry_get(host_registry, f"/{SUBJECT}")
        assert content["properties"]["assetId"] == {"const": "stream-orders"}
        rule = _registry_get(host_registry, f"/{SUBJECT}/rules/COMPATIBILITY")
        assert rule["config"] == "BACKWARD", rule
        print(f"OK stream apply {applied_id} topic={TOPIC} schema={SUBJECT}")

        _final, _undo_hash = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve stream rollback delete",
            timeout=timeout,
        )
        assert admin.observe_topic(TOPIC) is None
        assert _registry_absent(host_registry, f"/{SUBJECT}")
        print("OK stream rollback removed topic and schema artifact")
        e2e.http("DELETE", f"{api_url}/api/v1/projects/{project_id}", token=alice)
        created_projects.remove(project_id)

        # Flow 2: create, update, verify update and roll back to prior state.
        project_id, workspace_id, initial_asset = _setup_project(
            api_url, alice, PROJECT
        )
        created_projects.append(project_id)
        _apply_first, _initial_hash = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve initial stream create",
            timeout=timeout,
        )
        updated_payload = json.loads(json.dumps(initial_asset))
        updated_payload["name"] = "Orders Stream V2"
        updated_payload["owner"] = "platform-team"
        updated_payload["configuration"].update(
            {
                "retention": "3 days",
                "cleanupPolicy": "compact,delete",
                "schemaCompatibility": "FULL",
            }
        )
        _update_asset(api_url, "stream-orders", alice, updated_payload)
        expected_topic = {
            "partitions": 3,
            "retentionMs": 259_200_000,
            "cleanupPolicy": "compact,delete",
        }
        (updated_id, _updated_hash) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve stream update",
            timeout=timeout,
        )
        assert admin.observe_topic(TOPIC) == expected_topic
        meta = _registry_get(host_registry, f"/{SUBJECT}/meta")
        assert meta["name"] == "Orders Stream V2"
        assert "owner:platform-team" in meta["labels"]
        content = _registry_get(host_registry, f"/{SUBJECT}")
        assert content["title"] == "Orders Stream V2", content
        assert content["$schema"] == "http://json-schema.org/draft-07/schema#"
        rule = _registry_get(host_registry, f"/{SUBJECT}/rules/COMPATIBILITY")
        assert rule["config"] == "FULL", rule
        print(f"OK stream update {updated_id} topic configs and schema updated")

        _rollback_id, _restore_hash = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve stream update rollback",
            timeout=timeout,
        )
        assert admin.observe_topic(TOPIC) == {
            "partitions": 3,
            "retentionMs": 604_800_000,
            "cleanupPolicy": "delete",
        }
        meta = _registry_get(host_registry, f"/{SUBJECT}/meta")
        assert meta["name"] == "Orders Stream"
        assert "owner:orders-team" in meta["labels"]
        content = _registry_get(host_registry, f"/{SUBJECT}")
        assert content["properties"]["assetId"] == {"const": "stream-orders"}
        rule = _registry_get(host_registry, f"/{SUBJECT}/rules/COMPATIBILITY")
        assert rule["config"] == "BACKWARD", rule
        print("OK stream update rollback restored prior state")
        print("STREAM-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - report without secrets
        print(f"STREAM-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        for project_id in created_projects:
            try:
                e2e.http(
                    "DELETE",
                    f"{api_url}/api/v1/projects/{project_id}",
                    token=alice,
                )
            except Exception:  # noqa: BLE001 - best-effort cleanup
                pass
        _cleanup_stream(host_kafka, host_registry)


if __name__ == "__main__":
    raise SystemExit(main())
