#!/usr/bin/env python3
"""Live Stage 7 drill: deployment target pinning and cross-workspace link approval.

Registers a compose deployment target, smoke-validates it through Portainer,
pins a workspace to it, requests and approves a cross-workspace asset link with
classification checks, deploys a database asset through the pinned target and
rolls it back, then unpins the workspace and removes temporary metadata.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any

_E2E_PATH = Path(__file__).with_name("control-plane-e2e.py")
_spec = importlib.util.spec_from_file_location("control_plane_e2e", _E2E_PATH)
e2e = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(e2e)

PROJECT = "control-plane-stage7-e2e"
TARGET_NAME = "compose-stage7-e2e"
SCHEMA = "cp_stage7_e2e"
TABLE = "stage7_orders"
DEPLOY_PRINCIPAL = "product-orders-deploy"
RUNTIME_PRINCIPAL = "product-orders-runtime"


def _cleanup(api_url: str, alice: str, admin: str) -> None:
    try:
        for project in e2e.api(api_url, "GET", "/api/v1/projects", alice):
            if project.get("name") == PROJECT:
                e2e.http(
                    "DELETE",
                    f"{api_url}/api/v1/projects/{project['id']}",
                    token=alice,
                )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass
    try:
        for target in e2e.api(api_url, "GET", "/api/v1/deployment-targets", admin):
            if target.get("name") == TARGET_NAME:
                e2e.http(
                    "DELETE",
                    f"{api_url}/api/v1/deployment-targets/{target['id']}",
                    token=admin,
                )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


def _update_asset(
    api_url: str, asset_id: str, token: str, payload: dict[str, Any]
) -> tuple[int, Any]:
    current = e2e.api(api_url, "GET", f"/api/v1/assets/{asset_id}", token)
    version = str(current.get("version", 1))
    request = urllib.request.Request(
        f"{api_url}/api/v1/assets/{asset_id}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "If-Match": f'"{version}"',
        },
        method="PUT",
    )
    try:
        with urllib.request.urlopen(request, timeout=15.0) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, body.decode(errors="replace")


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
    plan = e2e.api(api_url, "GET", f"/api/v1/deployments/{deployment_id}/plan", bob)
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


def main() -> int:
    api_url = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
    dex_url = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
    uc_url = os.environ.get("UC_URL", "http://127.0.0.1:18080")
    catalog = "platform"
    timeout = float(os.environ.get("STAGE7_E2E_TIMEOUT", "120"))
    alice = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    bob = e2e.dex_password_token(dex_url, "bob@data-platform.local")
    carol = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    admin = e2e.dex_password_token(dex_url, "admin@data-platform.local")
    created = False
    try:
        _cleanup(api_url, alice, admin)
        target = e2e.api(
            api_url,
            "POST",
            "/api/v1/deployment-targets",
            admin,
            {
                "name": TARGET_NAME,
                "kind": "compose",
                "region": "local",
                "capabilities": ["database"],
                "credentialsRef": "secret://control-plane/portainer",
                "configuration": {"runtime": "portainer"},
                "quotas": {"maxAssets": 5},
                "networkPolicy": {"isolated": True, "allowedEgress": ["kafka:9092"]},
            },
            expected={201},
        )
        target_id = str(target["id"])
        assert target["healthStatus"] == "unknown"
        smoked = e2e.api(
            api_url,
            "POST",
            f"/api/v1/deployment-targets/{target_id}/smoke",
            bob,
            expected={200},
        )
        assert smoked["healthStatus"] == "healthy", smoked
        assert smoked["healthCheckedAt"]
        print(f"OK deployment target {target_id} smoke validated healthy")

        project = e2e.api(
            api_url,
            "POST",
            "/api/v1/projects",
            alice,
            {
                "name": PROJECT,
                "owner": "stage7-team",
                "projectProfile": "viewer",
                "description": "Stage 7 target and cross-workspace drill",
            },
            expected={201},
        )
        project_id = str(project["id"])
        created = True
        ws_a = e2e.api(
            api_url,
            "POST",
            f"/api/v1/projects/{project_id}/workspaces",
            alice,
            {
                "name": "production",
                "environment": "production",
                "logicalIsolation": False,
                "deploymentTargetId": target_id,
            },
            expected={201},
        )
        ws_b = e2e.api(
            api_url,
            "POST",
            f"/api/v1/projects/{project_id}/workspaces",
            alice,
            {
                "name": "staging",
                "environment": "staging",
                "logicalIsolation": True,
            },
            expected={201},
        )
        assert ws_a["deploymentTargetId"] == target_id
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
        asset_a = e2e.build_asset(
            asset_id="stage7-alpha-db",
            name="Stage7 Alpha Database",
            workspace_id=str(ws_a["id"]),
            owner="stage7-team",
            contract="CONTRACT-STAGE7-ORDERS",
            schema=SCHEMA,
            table=TABLE,
            catalog=catalog,
            service_principal=RUNTIME_PRINCIPAL,
        )
        asset_b = e2e.build_asset(
            asset_id="stage7-beta-db",
            name="Stage7 Beta Database",
            workspace_id=str(ws_b["id"]),
            owner="stage7-team",
            contract="CONTRACT-STAGE7-BETA",
            schema=SCHEMA,
            table="stage7_beta",
            catalog=catalog,
            service_principal=RUNTIME_PRINCIPAL,
        )
        for workspace, asset in ((ws_a, asset_a), (ws_b, asset_b)):
            e2e.api(
                api_url,
                "POST",
                f"/api/v1/workspaces/{workspace['id']}/assets",
                alice,
                asset,
                expected={201},
            )
        now = e2e.iso_now()
        for asset in (asset_a, asset_b):
            e2e.api(
                api_url,
                "POST",
                "/api/v1/trust/snapshots",
                alice,
                {
                    "assetId": asset["id"],
                    "observedAt": now,
                    "lastSuccessfulRun": now,
                    "sourceSystem": "control-plane-stage7-e2e",
                    "qualityStatus": "passing",
                    "healthStatus": "healthy",
                    "runtimeUpstream": [],
                },
                expected={201},
            )

        linked_payload = json.loads(json.dumps(asset_a))
        linked_payload["links"] = [
            {
                "role": "source",
                "targetAssetId": "stage7-beta-db",
                "protocol": "iceberg-rest",
                "dataClassification": "confidential",
            }
        ]
        status, payload = _update_asset(
            api_url, "stage7-alpha-db", alice, linked_payload
        )
        assert status == 422, (status, payload)
        requested_link = e2e.api(
            api_url,
            "POST",
            "/api/v1/cross-workspace-links",
            alice,
            {
                "assetId": "stage7-alpha-db",
                "targetAssetId": "stage7-beta-db",
                "role": "source",
                "protocol": "iceberg-rest",
                "dataClassification": "confidential",
                "rationale": "governed cross-workspace join",
            },
            expected={201},
        )
        approved = e2e.api(
            api_url,
            "POST",
            f"/api/v1/cross-workspace-links/{requested_link['id']}/approve",
            carol,
            {"rationale": "classification and contract reviewed"},
            expected={200},
        )
        assert approved["status"] == "approved"
        assert approved["approvedBy"] and approved["approvedBy"] != alice
        status, updated = _update_asset(
            api_url, "stage7-alpha-db", alice, linked_payload
        )
        assert status == 200, (status, updated)
        assert updated["links"][0]["targetAssetId"] == "stage7-beta-db"
        print("OK cross-workspace link approved and applied to asset link")

        requested = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{ws_a['id']}/deployments",
            bob,
            {"action": "plan", "rationale": "stage7 pinned target plan"},
            expected={202},
        )
        e2e.poll_deployment(
            api_url,
            str(requested["id"]),
            bob,
            target_statuses={"planned"},
            timeout=timeout,
            action="pinned target plan",
        )
        plan = e2e.api(
            api_url, "GET", f"/api/v1/deployments/{requested['id']}/plan", bob
        )
        assert plan["deploymentTargetId"] == target_id
        (applied_id, _plan) = _request_and_apply(
            api_url,
            str(ws_a["id"]),
            bob,
            carol,
            action="apply",
            rationale="approve pinned target apply",
            timeout=timeout,
        )
        runtime_dex = e2e.dex_client_token(
            dex_url,
            RUNTIME_PRINCIPAL,
            os.environ.get(
                "DEX_PRODUCT_ORDERS_RUNTIME_CLIENT_SECRET",
                "change-me-product-orders-runtime",
            ),
        )
        runtime_uc = e2e.uc_token(uc_url, runtime_dex)
        full_name = f"{catalog}.{SCHEMA}.{TABLE}"
        table_payload = e2e.api(
            uc_url,
            "GET",
            f"/api/2.1/unity-catalog/tables/{full_name}",
            runtime_uc,
        )
        assert table_payload["properties"]["control_plane.owner"] == "stage7-team"
        print(f"OK pinned target apply {applied_id} with target={target_id} table={full_name}")

        _rollback, _undo = _request_and_apply(
            api_url,
            str(ws_a["id"]),
            bob,
            carol,
            action="rollback",
            rationale="approve pinned target rollback",
            timeout=timeout,
        )
        table_after = e2e.http(
            "GET",
            f"{uc_url}/api/2.1/unity-catalog/tables/{full_name}",
            token=runtime_uc,
        )
        assert table_after[0] == 404
        unpinned = e2e.api(
            api_url,
            "PUT",
            f"/api/v1/workspaces/{ws_a['id']}/target",
            bob,
            {"deploymentTargetId": None},
            expected={200},
        )
        assert unpinned["deploymentTargetId"] is None
        print("OK pinned target rollback and workspace unpinned")

        e2e.http("DELETE", f"{api_url}/api/v1/projects/{project_id}", token=alice)
        created = False
        delete_status, delete_payload = e2e.http(
            "DELETE",
            f"{api_url}/api/v1/deployment-targets/{target_id}",
            token=admin,
        )
        assert delete_status == 204, (delete_status, delete_payload)
        print("STAGE7-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - no credentials printed
        print(f"STAGE7-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        if created:
            try:
                _cleanup(api_url, alice, admin)
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    raise SystemExit(main())
