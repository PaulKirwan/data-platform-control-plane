#!/usr/bin/env python3
"""Live report-adapter drill for Grafana dashboards and Metabase questions.

Runs two governed flows against the reference stack using local Dex users:
  1. Create/apply dashboard + question reports, verify Grafana dashboard and
     Metabase card, then rollback and verify both are removed.
  2. Re-create, update name/owner/refresh/audience/query, verify the update and
     roll back to restore the prior dashboard and question definitions before
     cleaning up temporary resources.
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

PROJECT = "control-plane-report-e2e"
WORKSPACE = "production"
DASHBOARD_ASSET_ID = "orders-dashboard-report"
QUESTION_ASSET_ID = "orders-question-report"
DASHBOARD_UID = "cp-report-" + hashlib.sha256(
    f"{DASHBOARD_ASSET_ID}:trips".encode()
).hexdigest()[:16]
DASHBOARD_NAMES = {
    "Orders Dashboard Report - trips",
    "Orders Dashboard Report V2 - trips",
}
CARD_NAMES = {
    "Orders Question Report - trips",
    "Orders Question Report V2 - trips",
}
DEPLOY_PRINCIPAL = "product-orders-deploy"
RUNTIME_PRINCIPAL = "product-orders-runtime"


def _grafana_auth() -> tuple[str, str]:
    return (
        os.environ.get("GRAFANA_USERNAME", "admin"),
        os.environ.get("GRAFANA_PASSWORD", "change-me-grafana"),
    )


def _metabase_config() -> tuple[str, str, str]:
    return (
        os.environ.get("METABASE_HOST_URL", "http://127.0.0.1:13001"),
        os.environ.get("METABASE_USERNAME", "admin@data-platform.local"),
        os.environ.get("METABASE_PASSWORD", "DataPlatform!2026"),
    )


def _metabase_session() -> tuple[str, dict[str, str]]:
    base, username, password = _metabase_config()
    response = httpx.post(
        f"{base}/api/session",
        json={"username": username, "password": password},
        timeout=10.0,
    )
    if response.status_code != 200:
        raise e2e.StepError(f"Metabase login failed with HTTP {response.status_code}")
    session = response.json().get("id")
    if not session:
        raise e2e.StepError("Metabase login returned no session id")
    return base, {"X-Metabase-Session": str(session)}


def _delete_named_projects(api_url: str, token: str, names: set[str]) -> None:
    for project in e2e.api(api_url, "GET", "/api/v1/projects", token):
        if project.get("name") in names:
            e2e.http(
                "DELETE",
                f"{api_url}/api/v1/projects/{project['id']}",
                token=token,
            )


def _cleanup_reports(host_grafana: str) -> None:
    for uid in {DASHBOARD_UID}:
        try:
            httpx.delete(
                f"{host_grafana}/api/dashboards/uid/{uid}",
                auth=_grafana_auth(),
                timeout=5.0,
            )
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
    try:
        base, headers = _metabase_session()
        cards = httpx.get(f"{base}/api/card", headers=headers, timeout=10.0).json()
        for card in cards:
            if (
                isinstance(card, dict)
                and card.get("name") in CARD_NAMES
                and not card.get("archived")
            ):
                httpx.delete(
                    f"{base}/api/card/{card['id']}",
                    headers=headers,
                    timeout=10.0,
                )
    except Exception:  # noqa: BLE001 - best-effort cleanup
        pass


def _report_assets(workspace_id: str) -> list[dict[str, Any]]:
    dashboard = e2e.build_asset(
        asset_id=DASHBOARD_ASSET_ID,
        name="Orders Dashboard Report",
        workspace_id=workspace_id,
        owner="orders-team",
        contract="CONTRACT-ORDERS-REPORT",
        schema="unused",
        table="unused",
        catalog="platform",
        service_principal=RUNTIME_PRINCIPAL,
    )
    dashboard.update(
        {
            "kind": "report",
            "description": "Governed orders dashboard report",
            "configuration": {
                "semanticModel": "trips",
                "refreshSchedule": "0 6 * * *",
                "format": "dashboard",
            },
        }
    )
    question = e2e.build_asset(
        asset_id=QUESTION_ASSET_ID,
        name="Orders Question Report",
        workspace_id=workspace_id,
        owner="orders-team",
        contract="CONTRACT-ORDERS-REPORT",
        schema="unused",
        table="unused",
        catalog="platform",
        service_principal=RUNTIME_PRINCIPAL,
    )
    question.update(
        {
            "kind": "report",
            "description": "Governed orders question report",
            "configuration": {
                "semanticModel": "trips",
                "refreshSchedule": "0 * * * *",
                "format": "question",
                "audience": "analyst",
                "query": "SELECT MEASURE(trips.count) AS trips FROM trips",
            },
        }
    )
    return [dashboard, question]


def _setup_project(
    api_url: str, alice: str
) -> tuple[str, str, list[dict[str, Any]]]:
    project = e2e.api(
        api_url,
        "POST",
        "/api/v1/projects",
        alice,
        {
            "name": PROJECT,
            "owner": "report-e2e-team",
            "projectProfile": "viewer",
            "description": "Stage 6.3 report adapter live drill",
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
    assets = _report_assets(workspace_id)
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
                "sourceSystem": "control-plane-report-e2e",
                "qualityStatus": "passing",
                "healthStatus": "healthy",
                "runtimeUpstream": [],
            },
            expected={201},
        )
    return project_id, workspace_id, assets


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


def _verify_dashboard(
    host_grafana: str,
    *,
    title: str,
    owner: str,
    audience: str,
    schedule: str,
) -> None:
    response = httpx.get(
        f"{host_grafana}/api/dashboards/uid/{DASHBOARD_UID}",
        auth=_grafana_auth(),
        timeout=10.0,
    )
    if response.status_code != 200:
        raise e2e.StepError(
            f"Grafana dashboard missing or error: HTTP {response.status_code}"
        )
    payload = response.json()
    assert payload["meta"]["folderTitle"] == "Platform"
    dashboard = payload["dashboard"]
    assert dashboard["title"] == title, dashboard["title"]
    assert f"owner:{owner}" in dashboard["tags"]
    assert "semantic-model:trips" in dashboard["tags"]
    assert f"audience:{audience}" in dashboard["tags"]
    content = dashboard["panels"][0]["options"]["content"]
    assert "trips" in content and schedule in content
    assert "CONTRACT-ORDERS-REPORT" in content


def _verify_card(
    *,
    name: str,
    owner: str,
    audience: str,
    schedule: str,
    query: str,
) -> None:
    base, headers = _metabase_session()
    cards = httpx.get(f"{base}/api/card", headers=headers, timeout=10.0).json()
    matches = [
        card
        for card in cards
        if isinstance(card, dict)
        and card.get("name") == name
        and not card.get("archived")
    ]
    if len(matches) != 1:
        raise e2e.StepError(
            f"expected one Metabase card named {name!r}, found {len(matches)}"
        )
    card = httpx.get(
        f"{base}/api/card/{matches[0]['id']}", headers=headers, timeout=10.0
    ).json()
    assert card["display"] == "table"
    query_obj = card["dataset_query"]
    native = query_obj.get("native")
    extracted = None
    if isinstance(native, dict):
        extracted = native.get("query")
    if extracted is None:
        for stage in query_obj.get("stages") or []:
            if isinstance(stage, dict):
                if isinstance(stage.get("native"), str):
                    extracted = stage["native"]
                    break
                if isinstance(stage.get("native"), dict):
                    extracted = stage["native"].get("query")
                    break
    assert extracted == query, (extracted, query)
    databases = httpx.get(f"{base}/api/database", headers=headers, timeout=10.0).json()
    db_name = next(
        (
            item["name"]
            for item in databases.get("data", [])
            if item["id"] == query_obj["database"]
        ),
        None,
    )
    assert db_name == "Cube semantic layer", db_name
    description = card.get("description") or ""
    assert owner in description
    assert audience in description
    assert schedule in description
    assert "CONTRACT-ORDERS-REPORT" in description


def main() -> int:
    api_url = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
    dex_url = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
    host_grafana = os.environ.get("GRAFANA_HOST_URL", "http://127.0.0.1:13000")
    timeout = float(os.environ.get("REPORT_E2E_TIMEOUT", "120"))
    alice = e2e.dex_password_token(dex_url, "alice@data-platform.local")
    bob = e2e.dex_password_token(dex_url, "bob@data-platform.local")
    carol = e2e.dex_password_token(dex_url, "carol@data-platform.local")
    created_projects: list[str] = []
    try:
        _delete_named_projects(api_url, alice, {PROJECT})
        _cleanup_reports(host_grafana)

        # Flow 1: create/apply/verify/rollback removal.
        project_id, workspace_id, _assets = _setup_project(api_url, alice)
        created_projects.append(project_id)
        requested = e2e.api(
            api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            bob,
            {"action": "plan", "rationale": "report plan"},
            expected={202},
        )
        e2e.poll_deployment(
            api_url,
            str(requested["id"]),
            bob,
            target_statuses={"planned"},
            timeout=timeout,
            action="report plan",
        )
        plan = e2e.api(
            api_url, "GET", f"/api/v1/deployments/{requested['id']}/plan", bob
        )
        steps = {step["assetId"]: step for step in plan["steps"]}
        assert steps[DASHBOARD_ASSET_ID]["operation"] == "create"
        assert steps[DASHBOARD_ASSET_ID]["afterState"]["resource"] == "grafana_dashboard"
        assert steps[DASHBOARD_ASSET_ID]["afterState"]["dashboard"]["uid"] == DASHBOARD_UID
        assert steps[QUESTION_ASSET_ID]["operation"] == "create"
        assert steps[QUESTION_ASSET_ID]["afterState"]["resource"] == "metabase_card"
        assert (
            steps[QUESTION_ASSET_ID]["afterState"]["card"]["name"]
            == "Orders Question Report - trips"
        )

        (applied_id, _plan) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve report create",
            timeout=timeout,
        )
        _verify_dashboard(
            host_grafana,
            title="Orders Dashboard Report - trips",
            owner="orders-team",
            audience="platform",
            schedule="0 6 * * *",
        )
        _verify_card(
            name="Orders Question Report - trips",
            owner="orders-team",
            audience="analyst",
            schedule="0 * * * *",
            query="SELECT MEASURE(trips.count) AS trips FROM trips",
        )
        print(f"OK report apply {applied_id} dashboard={DASHBOARD_UID} card=metabase")

        _final, _undo = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve report rollback",
            timeout=timeout,
        )
        assert (
            httpx.get(
                f"{host_grafana}/api/dashboards/uid/{DASHBOARD_UID}",
                auth=_grafana_auth(),
                timeout=10.0,
            ).status_code
            == 404
        )
        base, headers = _metabase_session()
        cards = httpx.get(f"{base}/api/card", headers=headers, timeout=10.0).json()
        assert not any(
            card.get("name") == "Orders Question Report - trips"
            for card in cards
            if isinstance(card, dict)
        )
        print("OK report rollback removed dashboard and Metabase question")
        e2e.http("DELETE", f"{api_url}/api/v1/projects/{project_id}", token=alice)
        created_projects.remove(project_id)

        # Flow 2: create/update/verify/rollback restore.
        project_id, workspace_id, assets = _setup_project(api_url, alice)
        created_projects.append(project_id)
        _apply_first, _initial_plan = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve initial report create",
            timeout=timeout,
        )
        dashboard_payload = json.loads(json.dumps(assets[0]))
        dashboard_payload["name"] = "Orders Dashboard Report V2"
        dashboard_payload["owner"] = "platform-team"
        dashboard_payload["configuration"].update(
            {
                "refreshSchedule": "0 12 * * *",
                "audience": "finance",
            }
        )
        question_payload = json.loads(json.dumps(assets[1]))
        question_payload["name"] = "Orders Question Report V2"
        question_payload["owner"] = "platform-team"
        question_payload["configuration"].update(
            {
                "refreshSchedule": "0 6 * * *",
                "audience": "finance",
                "query": "SELECT MEASURE(trips.revenue) AS revenue FROM trips",
            }
        )
        _update_asset(api_url, DASHBOARD_ASSET_ID, alice, dashboard_payload)
        _update_asset(api_url, QUESTION_ASSET_ID, alice, question_payload)
        (updated_id, _updated_plan) = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="apply",
            rationale="approve report update",
            timeout=timeout,
        )
        _verify_dashboard(
            host_grafana,
            title="Orders Dashboard Report V2 - trips",
            owner="platform-team",
            audience="finance",
            schedule="0 12 * * *",
        )
        _verify_card(
            name="Orders Question Report V2 - trips",
            owner="platform-team",
            audience="finance",
            schedule="0 6 * * *",
            query="SELECT MEASURE(trips.revenue) AS revenue FROM trips",
        )
        print(f"OK report update {updated_id} dashboard and Metabase question updated")

        _rollback_id, _restore_plan = _request_and_apply(
            api_url,
            workspace_id,
            bob,
            carol,
            action="rollback",
            rationale="approve report update rollback",
            timeout=timeout,
        )
        _verify_dashboard(
            host_grafana,
            title="Orders Dashboard Report - trips",
            owner="orders-team",
            audience="platform",
            schedule="0 6 * * *",
        )
        _verify_card(
            name="Orders Question Report - trips",
            owner="orders-team",
            audience="analyst",
            schedule="0 * * * *",
            query="SELECT MEASURE(trips.count) AS trips FROM trips",
        )
        print("OK report update rollback restored dashboard and question")
        print("REPORT-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - report without credentials
        print(f"REPORT-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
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
        _cleanup_reports(host_grafana)


if __name__ == "__main__":
    raise SystemExit(main())
