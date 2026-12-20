#!/usr/bin/env python3
"""Live drill for the remaining Stage 6 adapters.

Provisions, verifies and rolls back four governed assets:
  - web_interface -> Supabase Storage bucket + governance manifest
  - pipeline -> Supabase Storage manifest + Dagster job validation
  - component -> Portainer-managed Docker container
  - agent_tool -> read-only allow-listed contract in Supabase Storage
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

_E2E_PATH = Path(__file__).with_name("control-plane-e2e.py")
_spec = importlib.util.spec_from_file_location("control_plane_e2e", _E2E_PATH)
e2e = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(e2e)

PROJECT = "control-plane-remaining-e2e"
WORKSPACE = "production"
DEPLOY_PRINCIPAL = "product-orders-deploy"
RUNTIME_PRINCIPAL = "product-orders-runtime"
ASSET_IDS = (
    "orders-web-interface",
    "orders-pipeline",
    "orders-component",
    "orders-agent-tool",
)
BUCKETS = {
    "web": "cp-web-" + hashlib.sha256(b"orders-web-interface").hexdigest()[:12],
    "pipeline": "cp-pipe-" + hashlib.sha256(b"orders-pipeline").hexdigest()[:12],
    "agent": "cp-agent-" + hashlib.sha256(b"orders-agent-tool").hexdigest()[:12],
}


def _local_env() -> dict[str, str]:
    values: dict[str, str] = {}
    path = Path(__file__).resolve().parents[1] / "iac/.env"
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _supabase() -> tuple[str, dict[str, str]]:
    local = _local_env()
    base = os.environ.get("SUPABASE_HOST_URL", "http://127.0.0.1:54321")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or local.get(
        "SUPABASE_SERVICE_ROLE_KEY", ""
    )
    anon = os.environ.get("SUPABASE_ANON_KEY") or local.get(
        "SUPABASE_ANON_KEY", key
    )
    if not key:
        raise e2e.StepError("SUPABASE_SERVICE_ROLE_KEY is required for the live drill")
    return base, {"Authorization": f"Bearer {key}", "apikey": anon}


def _portainer() -> tuple[str, dict[str, str], int]:
    base = os.environ.get("PORTAINER_HOST_URL", "http://127.0.0.1:9002")
    username = os.environ.get("PORTAINER_USERNAME", "admin")
    password = os.environ.get("PORTAINER_PASSWORD", "Portainer-12")
    response = httpx.post(
        f"{base}/api/auth",
        json={"Username": username, "Password": password},
        timeout=10.0,
    )
    if response.status_code != 200:
        raise e2e.StepError(f"Portainer login failed with HTTP {response.status_code}")
    headers = {"Authorization": f"Bearer {response.json()['jwt']}"}
    endpoints = httpx.get(f"{base}/api/endpoints", headers=headers, timeout=10.0).json()
    endpoint = next(
        (item for item in endpoints if item.get("Status") == 1), endpoints[0]
    )
    return base, headers, int(endpoint["Id"])


def _delete_named_projects(api_url: str, token: str, names: set[str]) -> None:
    for project in e2e.api(api_url, "GET", "/api/v1/projects", token):
        if project.get("name") in names:
            e2e.http(
                "DELETE",
                f"{api_url}/api/v1/projects/{project['id']}",
                token=token,
            )


def _cleanup() -> None:
    try:
        base, headers = _supabase()
        for bucket in BUCKETS.values():
            httpx.delete(
                f"{base}/storage/v1/object/{bucket}/control-plane.json",
                headers=headers,
                timeout=5.0,
            )
            httpx.delete(
                f"{base}/storage/v1/bucket/{bucket}", headers=headers, timeout=5.0
            )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass
    try:
        base, headers, endpoint = _portainer()
        containers = httpx.get(
            f"{base}/api/endpoints/{endpoint}/docker/containers/json",
            headers=headers,
            params={"all": 1},
            timeout=10.0,
        ).json()
        for container in containers:
            labels = container.get("Labels") or {}
            if labels.get("control-plane.asset-id") == "orders-component":
                httpx.delete(
                    f"{base}/api/endpoints/{endpoint}/docker/containers/{container['Id']}",
                    headers=headers,
                    params={"force": "true"},
                    timeout=10.0,
                )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


def _assets(workspace_id: str) -> list[dict[str, Any]]:
    configs = [
        (
            "orders-web-interface",
            "Orders Web Interface",
            "CONTRACT-ORDERS-WEB-INTERFACE",
            {
                "route": "/orders",
                "authProfile": "oidc-pkce",
                "framework": "static-esm",
                "sourcePath": "web/orders",
            },
        ),
        (
            "orders-pipeline",
            "Orders Pipeline",
            "CONTRACT-ORDERS-PIPELINE",
            {
                "orchestrator": "dagster",
                "job": "reconcile_job",
                "schedule": "0 6 * * *",
                "engine": "spark",
                "inputs": ["platform.bronze.trips"],
                "outputs": ["platform.gold.trips"],
            },
        ),
        (
            "orders-component",
            "Orders Component",
            "CONTRACT-ORDERS-COMPONENT",
            {
                "runtime": "container",
                "image": "alpine:3.20",
                "entrypoint": "sh -c 'sleep 300'",
                "replicas": 1,
            },
        ),
        (
            "orders-agent-tool",
            "Orders Agent Tool",
            "CONTRACT-ORDERS-AGENT-TOOL",
            {
                "toolName": "orders-query",
                "readOnly": True,
                "maxRows": 1000,
                "timeoutSeconds": 30,
                "allowedTables": ["platform.kappa.trips", "platform.gold.trips"],
            },
        ),
    ]
    assets = []
    for asset_id, name, contract, config in configs:
        asset = e2e.build_asset(
            asset_id=asset_id,
            name=name,
            workspace_id=workspace_id,
            owner="orders-team",
            contract=contract,
            schema="unused",
            table="unused",
            catalog="platform",
            service_principal=RUNTIME_PRINCIPAL,
        )
        kind = {
            "orders-web-interface": "web_interface",
            "orders-pipeline": "pipeline",
            "orders-component": "component",
            "orders-agent-tool": "agent_tool",
        }[asset_id]
        asset["kind"] = kind
        asset["description"] = f"Governed {kind} asset"
        asset["configuration"] = config
        assets.append(asset)
    return assets


def _setup(api_url: str, alice: str) -> tuple[str, str]:
    project = e2e.api(
        api_url,
        "POST",
        "/api/v1/projects",
        alice,
        {
            "name": PROJECT,
            "owner": "remaining-e2e-team",
            "projectProfile": "viewer",
            "description": "Stage 6.4-6.7 remaining adapters live drill",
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
    assets = _assets(workspace_id)
    for asset in assets:
        e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/assets",
            alice,
            asset,
            expected={201},
        )
    now = e2e.iso_now()
    for asset in assets:
        e2e.api(
            api_url,
            "POST",
            "/api/v1/trust/snapshots",
            alice,
            {
                "assetId": asset["id"],
                "observedAt": now,
                "lastSuccessfulRun": now,
                "sourceSystem": "control-plane-remaining-e2e",
                "qualityStatus": "passing",
                "healthStatus": "healthy",
                "runtimeUpstream": [],
            },
            expected={201},
        )
    return project_id, workspace_id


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


def _storage_object(base: str, headers: dict[str, str], bucket: str) -> dict[str, Any]:
    bucket_response = httpx.get(
        f"{base}/storage/v1/bucket/{bucket}", headers=headers, timeout=10.0
    )
    if bucket_response.status_code != 200:
        raise e2e.StepError(
            f"storage bucket {bucket} missing: HTTP {bucket_response.status_code}"
        )
    assert bucket_response.json().get("public") is False
    response = httpx.get(
        f"{base}/storage/v1/object/{bucket}/control-plane.json",
        headers=headers,
        timeout=10.0,
    )
    if response.status_code != 200:
        raise e2e.StepError(
            f"storage object {bucket}/control-plane.json missing: HTTP {response.status_code}"
        )
    return response.json()


def main() -> int:
    api_url = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
    dex_url = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
    dagster_url = os.environ.get("DAGSTER_HOST_GRAPHQL_URL", "http://127.0.0.1:13002/graphql")
    timeout = float(os.environ.get("REMAINING_E2E_TIMEOUT", "180"))
    alice = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    bob = e2e.dex_password_token(dex_url, "bob@data-platform.local")
    carol = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    created_projects: list[str] = []
    try:
        _delete_named_projects(api_url, alice, {PROJECT})
        _cleanup()
        project_id, workspace_id = _setup(api_url, alice)
        created_projects.append(project_id)

        requested = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            bob,
            {"action": "plan", "rationale": "remaining adapters plan"},
            expected={202},
        )
        e2e.poll_deployment(
            api_url,
            str(requested["id"]),
            bob,
            target_statuses={"planned"},
            timeout=timeout,
            action="remaining adapters plan",
        )
        plan = e2e.api(
            api_url, "GET", f"/api/v1/deployments/{requested['id']}/plan", bob
        )
        steps = {step["assetId"]: step for step in plan["steps"]}
        assert set(steps) == set(ASSET_IDS)
        assert {step["operation"] for step in plan["steps"]} == {"create"}
        assert steps["orders-web-interface"]["afterState"]["bucket"]["name"] == BUCKETS["web"]
        assert steps["orders-pipeline"]["afterState"]["bucket"]["name"] == BUCKETS["pipeline"]
        assert steps["orders-component"]["afterState"]["component"]["replicas"] == 1
        assert steps["orders-agent-tool"]["afterState"]["bucket"]["name"] == BUCKETS["agent"]

        (applied_id, _plan) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve remaining adapter apply",
            timeout=timeout,
        )
        supabase_base, supabase_headers = _supabase()
        web_manifest = _storage_object(
            supabase_base, supabase_headers, BUCKETS["web"]
        )
        assert web_manifest["route"] == "/orders"
        assert web_manifest["authProfile"] == "oidc-pkce"
        assert web_manifest["framework"] == "static-esm"
        pipeline_manifest = _storage_object(
            supabase_base, supabase_headers, BUCKETS["pipeline"]
        )
        assert pipeline_manifest["job"] == "reconcile_job"
        assert pipeline_manifest["engine"] == "spark"
        assert pipeline_manifest["schedule"] == "0 6 * * *"
        agent_manifest = _storage_object(
            supabase_base, supabase_headers, BUCKETS["agent"]
        )
        assert agent_manifest["toolName"] == "orders-query"
        assert agent_manifest["readOnly"] is True
        assert agent_manifest["maxRows"] == 1000
        assert agent_manifest["allowedTables"] == [
            "platform.gold.trips",
            "platform.kappa.trips",
        ]
        dagster_response = httpx.post(
            dagster_url,
            json={
                "query": "{ repositoriesOrError { ... on RepositoryConnection { nodes { jobs { name } } } } }"
            },
            timeout=10.0,
        )
        assert dagster_response.status_code == 200
        jobs = {
            job["name"]
            for node in dagster_response.json()["data"]["repositoriesOrError"]["nodes"]
            for job in node["jobs"]
        }
        assert "reconcile_job" in jobs
        portainer_base, portainer_headers, endpoint = _portainer()
        containers = httpx.get(
            f"{portainer_base}/api/endpoints/{endpoint}/docker/containers/json",
            headers=portainer_headers,
            params={"all": 1},
            timeout=10.0,
        ).json()
        managed = [
            item
            for item in containers
            if (item.get("Labels") or {}).get("control-plane.asset-id")
            == "orders-component"
        ]
        assert len(managed) == 1, managed
        assert managed[0].get("State") == "running"
        details = httpx.get(
            f"{portainer_base}/api/endpoints/{endpoint}/docker/containers/{managed[0]['Id']}/json",
            headers=portainer_headers,
            timeout=10.0,
        ).json()
        assert details["Config"]["Image"] == "alpine:3.20"
        assert details["Config"]["Cmd"] == ["sh", "-c", "sleep 300"]
        assert details["Config"]["Labels"]["control-plane.owner"] == "orders-team"
        print(f"OK remaining adapters apply {applied_id} (web, pipeline, component, agent_tool)")

        _final, _undo = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve remaining adapter rollback",
            timeout=timeout,
        )
        for bucket in BUCKETS.values():
            response = httpx.get(
                f"{supabase_base}/storage/v1/bucket/{bucket}",
                headers=supabase_headers,
                timeout=10.0,
            )
            assert response.status_code in (400, 404), response.text[:200]
        remaining = httpx.get(
            f"{portainer_base}/api/endpoints/{endpoint}/docker/containers/json",
            headers=portainer_headers,
            params={"all": 1},
            timeout=10.0,
        ).json()
        assert not [
            item
            for item in remaining
            if (item.get("Labels") or {}).get("control-plane.asset-id")
            == "orders-component"
        ]
        print("OK remaining adapters rollback removed buckets/contracts and containers")
        e2e.http("DELETE", f"{api_url}/api/v1/projects/{project_id}", token=alice)
        created_projects.remove(project_id)
        print("REMAINING-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - report without credentials
        print(f"REMAINING-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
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
        _cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
