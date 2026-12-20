#!/usr/bin/env python3
"""Live logging-sink drill for telemetry Kafka topics and Grafana dashboards.

Runs two governed flows against the reference stack using local Dex users:
  1. Create/apply a logging asset, verify telemetry topic retention and the
     governed Grafana dashboard, then rollback and verify both are removed.
  2. Re-create, update retention/redaction/classification/alert-route/name and
     verify the update, then roll back and verify the prior dashboard and topic
     configuration are restored before cleaning up the temporary resources.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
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

PROJECT = "control-plane-logging-e2e"
WORKSPACE = "production"
DATASET = "platform.cp_logs_e2e"
TOPIC = "telemetry.live.cp_logs_e2e"
DASHBOARD_UID = "cp-log-" + hashlib.sha256(DATASET.encode()).hexdigest()[:16]
DEPLOY_PRINCIPAL = "product-orders-deploy"
RUNTIME_PRINCIPAL = "product-orders-runtime"


def _grafana_auth() -> tuple[str, str]:
    return (
        os.environ.get("GRAFANA_USERNAME", "admin"),
        os.environ.get("GRAFANA_PASSWORD", "change-me-grafana"),
    )


def _delete_named_projects(api_url: str, token: str, names: set[str]) -> None:
    for project in e2e.api(api_url, "GET", "/api/v1/projects", token):
        if project.get("name") in names:
            e2e.http(
                "DELETE",
                f"{api_url}/api/v1/projects/{project['id']}",
                token=token,
            )


def _cleanup_sink(host_kafka: str, host_grafana: str) -> None:
    admin = KafkaPythonAdmin(host_kafka, timeout=5.0)
    try:
        admin.delete_topic(TOPIC)
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass
    try:
        httpx.delete(
            f"{host_grafana}/api/dashboards/uid/{DASHBOARD_UID}",
            auth=_grafana_auth(),
            timeout=5.0,
        )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


def _grafana_dashboard(host_grafana: str) -> httpx.Response:
    return httpx.get(
        f"{host_grafana}/api/dashboards/uid/{DASHBOARD_UID}",
        auth=_grafana_auth(),
        timeout=10.0,
    )


def _logging_asset_payload(workspace_id: str) -> dict[str, Any]:
    asset = e2e.build_asset(
        asset_id="logging-orders",
        name="Orders Logging",
        workspace_id=workspace_id,
        owner="orders-team",
        contract="CONTRACT-ORDERS-LOGGING",
        schema="unused",
        table="unused",
        catalog="platform",
        service_principal=RUNTIME_PRINCIPAL,
    )
    asset["kind"] = "logging"
    asset["description"] = "Governed orders logging sink"
    asset["configuration"] = {
        "dataset": DATASET,
        "retention": "7 days",
        "redactionPolicy": "standard",
        "classificationFilter": ["internal"],
        "alertRoute": "platform-alerts",
    }
    return asset


def _setup_project(
    api_url: str, alice: str
) -> tuple[str, str, dict[str, Any]]:
    project = e2e.api(
        api_url,
        "POST",
        "/api/v1/projects",
        alice,
        {
            "name": PROJECT,
            "owner": "logging-e2e-team",
            "projectProfile": "viewer",
            "description": "Stage 6.2 logging sink live drill",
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
    asset = _logging_asset_payload(workspace_id)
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
            "assetId": "logging-orders",
            "observedAt": now,
            "lastSuccessfulRun": now,
            "sourceSystem": "control-plane-logging-e2e",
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
) -> tuple[dict[str, Any], dict[str, Any]]:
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
        api_url, "GET", f"/api/v1/deployments/{deployment_id}/plan", bob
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
    return final, plan


def _update_asset(
    api_url: str, asset_id: str, alice: str, payload: dict[str, Any]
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
    host_grafana = os.environ.get("GRAFANA_HOST_URL", "http://127.0.0.1:13000")
    timeout = float(os.environ.get("LOGGING_E2E_TIMEOUT", "120"))
    alice = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    bob = e2e.dex_password_token(dex_url, "bob@data-platform.local")
    carol = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    admin = KafkaPythonAdmin(host_kafka, timeout=5.0)
    created_projects: list[str] = []
    try:
        _delete_named_projects(api_url, alice, {PROJECT})
        _cleanup_sink(host_kafka, host_grafana)

        # Flow 1: plan, apply, verify, rollback to removal.
        project_id, workspace_id, _asset = _setup_project(api_url, alice)
        created_projects.append(project_id)
        requested = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            bob,
            {"action": "plan", "rationale": "logging plan"},
            expected={202},
        )
        e2e.poll_deployment(
            api_url,
            str(requested["id"]),
            bob,
            target_statuses={"planned"},
            timeout=timeout,
            action="logging plan",
        )
        plan = e2e.api(
            api_url, "GET", f"/api/v1/deployments/{requested['id']}/plan", bob
        )
        step = next(
            item
            for item in plan["steps"]
            if item["assetId"] == "logging-orders"
        )
        assert step["operation"] == "create"
        after = step["afterState"]
        assert after["topic"] == {
            "name": TOPIC,
            "retentionMs": 604_800_000,
            "cleanupPolicy": "delete",
        }
        assert after["observabilityTable"] == "obs.cp_logs_e2e"
        assert after["dashboard"]["uid"] == DASHBOARD_UID
        assert after["dashboard"]["folderTitle"] == "Platform"

        (applied_id, _plan) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve logging sink create",
            timeout=timeout,
        )
        observed_topic = admin.observe_topic(TOPIC)
        assert observed_topic == {
            "partitions": 1,
            "retentionMs": 604_800_000,
            "cleanupPolicy": "delete",
        }, observed_topic
        response = _grafana_dashboard(host_grafana)
        assert response.status_code == 200, response.text[:200]
        payload = response.json()
        assert payload["meta"]["folderTitle"] == "Platform"
        dashboard = payload["dashboard"]
        assert dashboard["title"] == "Orders Logging - " + DATASET
        assert "owner:orders-team" in dashboard["tags"]
        assert "dataset:" + DATASET in dashboard["tags"]
        content = dashboard["panels"][0]["options"]["content"]
        assert TOPIC in content and "obs.cp_logs_e2e" in content
        assert "7 days" in content and "standard" in content
        print(f"OK logging apply {applied_id} topic={TOPIC} dashboard={DASHBOARD_UID}")

        _final, _undo = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve logging sink rollback",
            timeout=timeout,
        )
        assert admin.observe_topic(TOPIC) is None
        assert _grafana_dashboard(host_grafana).status_code == 404
        print("OK logging rollback removed topic and dashboard")
        e2e.http("DELETE", f"{api_url}/api/v1/projects/{project_id}", token=alice)
        created_projects.remove(project_id)

        # Flow 2: create, update, verify update and roll back to prior state.
        project_id, workspace_id, initial_asset = _setup_project(api_url, alice)
        created_projects.append(project_id)
        _apply_first, _initial_plan = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve initial logging sink",
            timeout=timeout,
        )
        updated_payload = json.loads(json.dumps(initial_asset))
        updated_payload["name"] = "Orders Logging V2"
        updated_payload["owner"] = "platform-team"
        updated_payload["configuration"].update(
            {
                "retention": "14 days",
                "redactionPolicy": "strict",
                "classificationFilter": ["internal", "confidential"],
                "alertRoute": "orders-alerts",
            }
        )
        _update_asset(api_url, "logging-orders", alice, updated_payload)
        (updated_id, _updated_plan) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve logging sink update",
            timeout=timeout,
        )
        observed_topic = admin.observe_topic(TOPIC)
        assert observed_topic is not None
        assert observed_topic["retentionMs"] == 14 * 86_400_000
        payload = _grafana_dashboard(host_grafana).json()
        dashboard = payload["dashboard"]
        assert dashboard["title"] == "Orders Logging V2 - " + DATASET
        assert "owner:platform-team" in dashboard["tags"]
        assert "alert-route:orders-alerts" in dashboard["tags"]
        content = dashboard["panels"][0]["options"]["content"]
        assert "14 days" in content and "strict" in content
        assert "confidential, internal" in content
        assert "orders-alerts" in content
        print(f"OK logging update {updated_id} topic retention and dashboard updated")

        _rollback_id, _restore_plan = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve logging sink update rollback",
            timeout=timeout,
        )
        observed_topic = admin.observe_topic(TOPIC)
        assert observed_topic is not None
        assert observed_topic["retentionMs"] == 7 * 86_400_000
        payload = _grafana_dashboard(host_grafana).json()
        dashboard = payload["dashboard"]
        assert dashboard["title"] == "Orders Logging - " + DATASET
        assert "owner:orders-team" in dashboard["tags"]
        assert "alert-route:platform-alerts" in dashboard["tags"]
        content = dashboard["panels"][0]["options"]["content"]
        assert "7 days" in content and "standard" in content
        print("OK logging update rollback restored prior sink state")
        print("LOGGING-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - report without credentials
        print(f"LOGGING-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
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
        _cleanup_sink(host_kafka, host_grafana)


if __name__ == "__main__":
    raise SystemExit(main())
