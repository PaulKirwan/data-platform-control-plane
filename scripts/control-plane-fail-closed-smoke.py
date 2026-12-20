#!/usr/bin/env python3
"""Fail-closed live smoke checks for Phase 5.3 workflow integrity.

Verifies against the running reference stack:
  1. Self-approval: an admin who requests apply cannot approve their own task
     (HTTP 409 separation_of_duties_violation) and the deployment stays waiting.
  2. Stale plan: after a plan-bound approval task is created, changing the
     asset state causes the approved apply to fail closed with plan_changed
     without creating Unity Catalog tables.

The script uses the same local Dex users and API as `control-plane-e2e.py` and
deletes the temporary project metadata it creates.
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

_E2E_PATH = Path(__file__).with_name("control-plane-e2e.py")
_spec = importlib.util.spec_from_file_location("control_plane_e2e", _E2E_PATH)
e2e = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(e2e)


def _delete_named_projects(api_url: str, token: str, names: set[str]) -> None:
    for project in e2e.api(api_url, "GET", "/api/v1/projects", token):
        if project.get("name") in names:
            e2e.http(
                "DELETE",
                f"{api_url}/api/v1/projects/{project['id']}",
                token=token,
            )


def _setup_workspace(
    api_url: str,
    builder_token: str,
    *,
    project_name: str,
    workspace: str,
    catalog: str,
    schema: str,
    deploy_principal: str,
    runtime_principal: str,
    asset_id: str,
    table: str,
) -> tuple[str, str, str, dict[str, Any]]:
    project = e2e.api(
        api_url,
        "POST",
        "/api/v1/projects",
        builder_token,
        {
            "name": project_name,
            "owner": "failclosed-team",
            "projectProfile": "viewer",
            "description": "Phase 5.3 fail-closed live smoke",
        },
        expected={201},
    )
    project_id = str(project["id"])
    workspace_payload = e2e.api(
        api_url,
        "POST",
        f"/api/v1/projects/{project_id}/workspaces",
        builder_token,
        {
            "name": workspace,
            "environment": "production",
            "logicalIsolation": True,
        },
        expected={201},
    )
    workspace_id = str(workspace_payload["id"])
    for name, purpose, profile in (
        (deploy_principal, "deploy", "deployer"),
        (runtime_principal, "runtime", "runtime"),
    ):
        e2e.api(
            api_url,
            "POST",
            f"/api/v1/projects/{project_id}/service-principals",
            builder_token,
            {"name": name, "purpose": purpose, "projectProfile": profile},
            expected={201},
        )
    asset = e2e.build_asset(
        asset_id=asset_id,
        name="Fail-closed Orders Database",
        workspace_id=workspace_id,
        owner="orders-team",
        contract="CONTRACT-FAILCLOSED-ORDERS",
        schema=schema,
        table=table,
        catalog=catalog,
        service_principal=runtime_principal,
    )
    e2e.api(
        api_url,
        "POST",
        f"/api/v1/workspaces/{workspace_id}/assets",
        builder_token,
        asset,
        expected={201},
    )
    now = e2e.iso_now()
    e2e.api(
        api_url,
        "POST",
        "/api/v1/trust/snapshots",
        builder_token,
        {
            "assetId": asset_id,
            "observedAt": now,
            "lastSuccessfulRun": now,
            "sourceSystem": "control-plane-fail-closed-smoke",
            "qualityStatus": "passing",
            "healthStatus": "healthy",
            "runtimeUpstream": [],
        },
        expected={201},
    )
    return project_id, workspace_id, asset_id, asset


def _task_for_deployment(
    api_url: str, deployment_id: str, token: str, timeout: float
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        tasks = e2e.api(api_url, "GET", "/api/v1/workflows/tasks", token)
        for item in tasks:
            if (
                isinstance(item, dict)
                and item.get("deploymentId") == deployment_id
                and item.get("status") in ("open", "claimed")
            ):
                return item
        time.sleep(1.0)
    raise e2e.StepError(f"task for deployment {deployment_id} did not appear")


def main() -> int:
    api_url = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
    dex_url = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
    uc_url = os.environ.get("UC_URL", "http://127.0.0.1:18080")
    catalog = "platform"
    deploy_principal = "product-orders-deploy"
    runtime_principal = "product-orders-runtime"
    workspace = "production"
    self_project = "control-plane-failclosed-self"
    stale_project = "control-plane-failclosed-stale"
    created_projects: list[str] = []

    admin = e2e.dex_password_token(dex_url, "admin@data-platform.local")
    alice = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    bob = e2e.dex_password_token(dex_url, "bob@data-platform.local")
    carol = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    _delete_named_projects(api_url, alice, {self_project, stale_project})
    try:
        # 1. Self-approval fails closed at task completion.
        project_id, workspace_id, _asset_id, _asset = _setup_workspace(
            api_url,
            admin,
            project_name=self_project,
            workspace=workspace,
            catalog=catalog,
            schema="cp_failclosed_self",
            deploy_principal=deploy_principal,
            runtime_principal=runtime_principal,
            asset_id="failclosed-self-db",
            table="orders",
        )
        created_projects.append(project_id)
        requested = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            admin,
            {"action": "apply", "rationale": "self-approval smoke"},
            expected={202},
        )
        deployment_id = str(requested["id"])
        awaiting = e2e.poll_deployment(
            api_url,
            deployment_id,
            admin,
            target_statuses={"awaiting_approval"},
            timeout=60.0,
            action="self-approval plan",
        )
        task = _task_for_deployment(api_url, deployment_id, admin, 60.0)
        assert task.get("planHash") == awaiting.get("planHash")
        status, payload = e2e.http(
            "POST",
            f"{api_url}/api/v1/workflows/tasks/{task['taskId']}/complete",
            token=admin,
            json_body={"decision": "approve", "rationale": "self approval"},
        )
        error = (payload or {}).get("error") if isinstance(payload, dict) else {}
        if (
            status != 409
            or not isinstance(error, dict)
            or error.get("code") != "separation_of_duties_violation"
        ):
            raise e2e.StepError(
                f"self-approval did not fail closed with 409: HTTP {status} {payload}"
            )
        still = e2e.api(api_url, "GET", f"/api/v1/deployments/{deployment_id}", admin)
        assert still.get("status") == "awaiting_approval", still
        e2e.api(
            api_url,
            "POST",
            f"/api/v1/workflows/tasks/{task['taskId']}/complete",
            admin,
            {"decision": "reject", "rationale": "cleanup self-approval smoke"},
            expected={200},
        )
        print("OK self-approval rejected with separation_of_duties_violation")
        e2e.http("DELETE", f"{api_url}/api/v1/projects/{project_id}", token=alice)
        created_projects.remove(project_id)

        # 2. Drifted asset state fails closed with plan_changed after approval.
        project_id, workspace_id, asset_id, asset_payload = _setup_workspace(
            api_url,
            alice,
            project_name=stale_project,
            workspace=workspace,
            catalog=catalog,
            schema="cp_failclosed_stale",
            deploy_principal=deploy_principal,
            runtime_principal=runtime_principal,
            asset_id="failclosed-stale-db",
            table="orders",
        )
        created_projects.append(project_id)
        requested = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            bob,
            {"action": "apply", "rationale": "stale plan smoke"},
            expected={202},
        )
        deployment_id = str(requested["id"])
        awaiting = e2e.poll_deployment(
            api_url,
            deployment_id,
            bob,
            target_statuses={"awaiting_approval"},
            timeout=60.0,
            action="stale plan awaiting approval",
        )
        current_asset = e2e.api(api_url, "GET", f"/api/v1/assets/{asset_id}", alice)
        version = str(current_asset.get("version", 1))
        payload = {**asset_payload, "owner": "drifted-team"}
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
                raise e2e.StepError(
                    f"asset update failed: HTTP {response.status}"
                )
        task = _task_for_deployment(api_url, deployment_id, carol, 60.0)
        assert task.get("planHash") == awaiting.get("planHash")
        e2e.find_and_complete_task(
            api_url,
            deployment_id,
            carol,
            decision="approve",
            rationale="plan reviewed before drift became visible",
            timeout=60.0,
            expected_plan_hash=awaiting.get("planHash"),
        )
        failed = e2e.poll_deployment(
            api_url,
            deployment_id,
            bob,
            target_statuses={"failed"},
            timeout=60.0,
            action="stale plan apply",
        )
        summary = str(failed.get("summary") or "").lower()
        if "plan" not in summary:
            raise e2e.StepError(f"stale plan failure summary not plan-related: {failed}")
        runtime_dex = e2e.dex_client_token(
            dex_url,
            runtime_principal,
            os.environ.get(
                "DEX_PRODUCT_ORDERS_RUNTIME_CLIENT_SECRET",
                "change-me-product-orders-runtime",
            ),
        )
        runtime_uc = e2e.uc_token(uc_url, runtime_dex)
        status, _ = e2e.http(
            "GET",
            f"{uc_url}/api/2.1/unity-catalog/tables/{catalog}.cp_failclosed_stale.orders",
            token=runtime_uc,
        )
        if status != 404:
            raise e2e.StepError(
                f"stale plan created a table despite fail-closed expectation (HTTP {status})"
            )
        print("OK changed state after approval failed closed with plan_changed")
        return 0
    except Exception as exc:  # noqa: BLE001 - report without secrets
        print(f"FAIL-CLOSED-SMOKE-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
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


if __name__ == "__main__":
    raise SystemExit(main())
