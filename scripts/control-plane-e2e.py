#!/usr/bin/env python3
"""End-to-end reference drill for the base control plane.

Creates a new project, workspace, product service-principal bindings and
governed database assets; records trust observations; requests a deterministic
plan; requests apply and completes the Flowable approval task; verifies the
created Unity Catalog/Iceberg tables and grants; records a deployment trust
observation; rolls back and verifies the resources are removed; then deletes
the project metadata (unless --keep is passed).

The script uses real OIDC identities issued by the reference Dex provider:
  - builder:  alice@data-platform.local  (product-builders)
  - deployer: bob@data-platform.local    (product-deployers)
  - approver: carol@data-platform.local  (platform-approvers)
Local reference password is "password" (placeholder only). Tokens and
service-principal credentials are never printed.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any


class StepError(RuntimeError):
    pass


def iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def http(
    method: str,
    url: str,
    *,
    token: str | None = None,
    json_body: Any | None = None,
    form: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> tuple[int, Any]:
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if json_body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(json_body).encode("utf-8")
    elif form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urllib.parse.urlencode(form).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
    except (urllib.error.URLError, OSError) as exc:
        raise StepError(f"request to {url} failed: {exc.__class__.__name__}") from exc
    if not raw:
        return status, None
    try:
        return status, json.loads(raw.decode("utf-8"))
    except ValueError:
        return status, raw.decode("utf-8", errors="replace")


def expect(status: int, expected: set[int], payload: Any, action: str) -> Any:
    if status not in expected:
        detail = ""
        if isinstance(payload, dict):
            detail = str(payload.get("error") or payload.get("message") or "")[:500]
        elif payload is not None:
            detail = str(payload)[:500]
        raise StepError(f"{action} failed with HTTP {status}: {detail}")
    return payload


def jwks_subject(token: str) -> str:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return str(json.loads(base64.urlsafe_b64decode(payload)).get("sub", ""))
    except Exception:  # noqa: BLE001 - verification only
        return ""


def dex_password_token(dex_url: str, email: str) -> str:
    status, payload = http(
        "POST",
        f"{dex_url}/token",
        form={
            "grant_type": "password",
            "username": email,
            "password": "password",
            "client_id": "control-plane",
            "scope": "openid profile email groups",
        },
    )
    expect(status, {200}, payload, f"password token for {email}")
    return str(payload["access_token"])


def dex_client_token(dex_url: str, client_id: str, client_secret: str) -> str:
    status, payload = http(
        "POST",
        f"{dex_url}/token",
        form={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": "openid groups",
        },
    )
    expect(status, {200}, payload, f"service-principal token for {client_id}")
    return str(payload["access_token"])


def uc_token(uc_url: str, dex_token: str) -> str:
    status, payload = http(
        "POST",
        f"{uc_url}/api/1.0/unity-control/auth/tokens",
        form={
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "subject_token": dex_token,
            "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
            "requested_token_type": "urn:ietf:params:oauth:token-type:access_token",
        },
    )
    expect(status, {200}, payload, "Unity Catalog token exchange")
    return str(payload["access_token"])


def api(
    api_url: str,
    method: str,
    path: str,
    token: str,
    body: Any | None = None,
    *,
    expected: set[int] = {200},
) -> Any:
    status, payload = http(
        method, f"{api_url}{path}", token=token, json_body=body
    )
    return expect(status, expected, payload, f"{method} {path}")


def poll_deployment(
    api_url: str,
    deployment_id: str,
    token: str,
    *,
    target_statuses: set[str],
    timeout: float,
    action: str,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        status, payload = http(
            "GET",
            f"{api_url}/api/v1/deployments/{deployment_id}",
            token=token,
        )
        expect(status, {200}, payload, f"poll deployment {deployment_id}")
        last = payload
        if payload.get("status") in target_statuses:
            return payload
        if payload.get("status") == "failed" and "failed" not in target_statuses:
            raise StepError(
                f"{action} failed: {payload.get('summary') or 'deployment failed'}"
            )
        time.sleep(1.0)
    raise StepError(
        f"{action} timed out; last status={last.get('status')!r} summary={last.get('summary')!r}"
    )


def find_and_complete_task(
    api_url: str,
    deployment_id: str,
    approver_token: str,
    *,
    decision: str,
    rationale: str,
    timeout: float,
    expected_plan_hash: str | None = None,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    task: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        tasks = api(api_url, "GET", "/api/v1/workflows/tasks", approver_token)
        matches = [
            item
            for item in tasks
            if isinstance(item, dict)
            and item.get("deploymentId") == deployment_id
            and item.get("status") in ("open", "claimed")
        ]
        if matches:
            task = matches[0]
            break
        time.sleep(1.0)
    if task is None:
        raise StepError(f"approval task for deployment {deployment_id} did not appear")
    if expected_plan_hash:
        if task.get("planHash") != expected_plan_hash:
            raise StepError(
                "approval task is not bound to the planned planHash: "
                f"task={task.get('planHash')!r} deployment={expected_plan_hash!r}"
            )
        if not task.get("planSummary") or task.get("gateAllowed") is not True:
            raise StepError("approval task is missing plan summary/gate facts")
    task_id = str(task["taskId"])
    claimed = api(
        api_url, "POST", f"/api/v1/workflows/tasks/{task_id}/claim", approver_token
    )
    if claimed.get("status") != "claimed":
        raise StepError("workflow task claim did not return claimed status")
    unclaimed = api(
        api_url,
        "POST",
        f"/api/v1/workflows/tasks/{task_id}/unclaim",
        approver_token,
    )
    if unclaimed.get("status") != "open":
        raise StepError("workflow task unclaim did not return open status")
    completed = api(
        api_url,
        "POST",
        f"/api/v1/workflows/tasks/{task_id}/complete",
        approver_token,
        {"decision": decision, "rationale": rationale},
        expected={200},
    )
    return completed


def build_asset(
    *,
    asset_id: str,
    name: str,
    workspace_id: str,
    owner: str,
    contract: str,
    schema: str,
    table: str,
    catalog: str,
    service_principal: str,
    links: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": asset_id,
        "name": name,
        "description": f"Control-plane e2e governed asset {asset_id}",
        "kind": "database",
        "workspaceId": workspace_id,
        "owner": owner,
        "classification": "internal",
        "freshnessSla": "15 minutes",
        "schemaVersion": "1.0.0",
        "contract": contract,
        "projectProfile": "viewer",
        "servicePrincipal": service_principal,
        "configuration": {
            "catalog": catalog,
            "schema": schema,
            "table": table,
            "format": "iceberg",
        },
        "links": links or [],
        "trust": {
            "status": "published",
            "discoverability": "catalog",
            "quality": {
                "checks": [
                    {
                        "id": "not-null",
                        "description": "key columns are populated",
                        "severity": "error",
                        "threshold": "99%",
                    }
                ],
                "quarantineTarget": f"quarantine.{schema}",
                "deploymentGate": "block-deploy",
            },
            "lineage": {
                "mode": "both",
                "sourceSystem": "openlineage",
                "provenanceFields": ["trip_id"],
            },
            "compatibility": {
                "schemaCompatibility": "backward",
                "deprecationPolicy": "90 days notice",
                "breakingChangeApproval": "project-owner-and-platform-approver",
            },
            "observability": {
                "healthChecks": ["serving-api /health"],
                "freshnessMetric": "pipeline.orders.last_success_timestamp",
                "alertRoute": "platform-alerts",
                "lineageEventStream": "openlineage/orders",
            },
            "support": {
                "contact": "orders-team@example.test",
                "runbook": "docs/runbooks/orders.md",
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default=os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100"))
    parser.add_argument("--dex-url", default=os.environ.get("DEX_URL", "http://127.0.0.1:5556"))
    parser.add_argument("--uc-url", default=os.environ.get("UC_URL", "http://127.0.0.1:18080"))
    parser.add_argument("--project", default="control-plane-e2e")
    parser.add_argument("--workspace", default="production")
    parser.add_argument("--catalog", default="platform")
    parser.add_argument("--schema", default="cp_e2e_orders")
    parser.add_argument("--raw-table", default="raw_trips")
    parser.add_argument("--orders-table", default="orders")
    parser.add_argument("--deploy-principal", default="product-orders-deploy")
    parser.add_argument("--runtime-principal", default="product-orders-runtime")
    parser.add_argument(
        "--runtime-client-secret",
        default=os.environ.get(
            "DEX_PRODUCT_ORDERS_RUNTIME_CLIENT_SECRET",
            "change-me-product-orders-runtime",
        ),
    )
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--keep", action="store_true", help="keep project metadata after rollback")
    args = parser.parse_args(argv)

    project_id = ""
    workspace_id = ""
    created = False
    step = "start"
    try:
        builder = dex_password_token(args.dex_url, "alice@data-platform.local")
        deployer = dex_password_token(args.dex_url, "bob@data-platform.local")
        approver = dex_password_token(args.dex_url, "carol@data-platform.local")
        me = api(args.api_url, "GET", "/api/v1/me/permissions", builder)
        assert "asset.write" in me["permissions"]
        assert "deployment.apply" in api(args.api_url, "GET", "/api/v1/me/permissions", deployer)["permissions"]
        assert "deployment.approve" in api(args.api_url, "GET", "/api/v1/me/permissions", approver)["permissions"]
        print("OK auth local OIDC users and profile permissions")

        step = "create project"
        project = api(
            args.api_url,
            "POST",
            "/api/v1/projects",
            builder,
            {
                "name": args.project,
                "owner": "e2e-team",
                "projectProfile": "viewer",
                "description": "Control-plane end-to-end drill project",
            },
            expected={201},
        )
        project_id = str(project["id"])
        created = True
        print(f"OK project {project_id} name={args.project}")

        step = "create workspace"
        workspace = api(
            args.api_url,
            "POST",
            f"/api/v1/projects/{project_id}/workspaces",
            builder,
            {
                "name": args.workspace,
                "environment": "production",
                "logicalIsolation": True,
            },
            expected={201},
        )
        workspace_id = str(workspace["id"])
        print(f"OK workspace {workspace_id} name={args.workspace}")

        step = "register service principals"
        for name, purpose, profile in (
            (args.deploy_principal, "deploy", "deployer"),
            (args.runtime_principal, "runtime", "runtime"),
        ):
            api(
                args.api_url,
                "POST",
                f"/api/v1/projects/{project_id}/service-principals",
                builder,
                {"name": name, "purpose": purpose, "projectProfile": profile},
                expected={201},
            )
        print(
            "OK service principals "
            f"{args.deploy_principal} (deployer), {args.runtime_principal} (runtime)"
        )

        step = "create assets"
        raw_asset_id = "raw-trips-db"
        orders_asset_id = "orders-db"
        assets = [
            build_asset(
                asset_id=raw_asset_id,
                name="Raw Trips Database",
                workspace_id=workspace_id,
                owner="orders-team",
                contract="CONTRACT-RAW-TRIPS-DB",
                schema=args.schema,
                table=args.raw_table,
                catalog=args.catalog,
                service_principal=args.runtime_principal,
            ),
            build_asset(
                asset_id=orders_asset_id,
                name="Orders Database",
                workspace_id=workspace_id,
                owner="orders-team",
                contract="CONTRACT-ORDERS-DB",
                schema=args.schema,
                table=args.orders_table,
                catalog=args.catalog,
                service_principal=args.runtime_principal,
                links=[
                    {
                        "role": "source",
                        "targetAssetId": raw_asset_id,
                        "protocol": "iceberg-rest",
                        "dataClassification": "internal",
                    }
                ],
            ),
        ]
        for asset in assets:
            api(
                args.api_url,
                "POST",
                f"/api/v1/workspaces/{workspace_id}/assets",
                builder,
                asset,
                expected={201},
            )
        print(f"OK assets {raw_asset_id}, {orders_asset_id} in workspace {workspace_id}")

        step = "record pre-deployment trust observations"
        now = iso_now()
        for asset in assets:
            api(
                args.api_url,
                "POST",
                "/api/v1/trust/snapshots",
                builder,
                {
                    "assetId": asset["id"],
                    "observedAt": now,
                    "lastSuccessfulRun": now,
                    "sourceSystem": "control-plane-e2e-preflight",
                    "qualityStatus": "passing",
                    "healthStatus": "healthy",
                    "runtimeUpstream": [],
                },
                expected={201},
            )
        print("OK trust observations fresh/passing/healthy")

        step = "request plan"
        plan_request = api(
            args.api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            deployer,
            {"action": "plan", "rationale": "initial governed plan"},
            expected={202},
        )
        plan_deployment_id = str(plan_request["id"])
        plan_deployment = poll_deployment(
            args.api_url,
            plan_deployment_id,
            deployer,
            target_statuses={"planned"},
            timeout=args.timeout,
            action="plan",
        )
        plan = api(
            args.api_url,
            "GET",
            f"/api/v1/deployments/{plan_deployment_id}/plan",
            deployer,
        )
        operations = {item["assetId"]: item["operation"] for item in plan["steps"]}
        assert operations == {raw_asset_id: "create", orders_asset_id: "create"}, operations
        assert plan["gateResult"]["allowed"] is True
        print(
            f"OK plan {plan_deployment_id} hash={plan_deployment['planHash']} "
            f"steps={len(plan['steps'])} gate=allowed"
        )

        step = "request apply and approve"
        apply_request = api(
            args.api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            deployer,
            {"action": "apply", "rationale": "approved governed rollout"},
            expected={202},
        )
        apply_deployment_id = str(apply_request["id"])
        awaiting = poll_deployment(
            args.api_url,
            apply_deployment_id,
            deployer,
            target_statuses={"awaiting_approval"},
            timeout=args.timeout,
            action="apply approval wait",
        )
        assert awaiting.get("processInstanceId"), "apply must have a Flowable process instance"
        task = find_and_complete_task(
            args.api_url,
            apply_deployment_id,
            approver,
            decision="approve",
            rationale="plan reviewed; approve apply",
            timeout=args.timeout,
            expected_plan_hash=awaiting.get("planHash"),
        )
        assert task["status"] == "completed"
        approvals = api(
            args.api_url,
            "GET",
            f"/api/v1/deployments/{apply_deployment_id}/approvals",
            deployer,
        )
        assert any(
            item.get("planHash") == awaiting.get("planHash")
            and item.get("approverSubject")
            for item in approvals
        ), approvals
        instances = api(
            args.api_url,
            "GET",
            f"/api/v1/workflows/instances?deploymentId={apply_deployment_id}",
            deployer,
        )
        assert instances and instances[0]["metadata"]["planHash"] == awaiting.get("planHash")
        applied = poll_deployment(
            args.api_url,
            apply_deployment_id,
            deployer,
            target_statuses={"applied"},
            timeout=args.timeout,
            action="apply",
        )
        assert applied.get("executedAs") == args.runtime_principal, applied.get("executedAs")
        print(
            f"OK apply {apply_deployment_id} approved via Flowable task {task['taskId']} "
            f"executedAs={applied['executedAs']}"
        )

        step = "verify deployed Unity Catalog tables and grants"
        runtime_dex = dex_client_token(
            args.dex_url, args.runtime_principal, args.runtime_client_secret
        )
        runtime_subject = jwks_subject(runtime_dex)
        runtime_uc = uc_token(args.uc_url, runtime_dex)
        fully_qualified = [
            f"{args.catalog}.{args.schema}.{ops['table']}"
            for ops in (
                {"table": args.raw_table},
                {"table": args.orders_table},
            )
        ]
        for full_name in fully_qualified:
            table_payload = api(
                args.uc_url,
                "GET",
                f"/api/2.1/unity-catalog/tables/{full_name}",
                runtime_uc,
            )
            props = table_payload.get("properties") or {}
            assert props.get("control_plane.owner") == "orders-team", props
            assert props.get("control_plane.contract", "").startswith("CONTRACT-"), props
            assert props.get("control_plane.classification") == "internal", props
            permissions = api(
                args.uc_url,
                "GET",
                f"/api/2.1/unity-catalog/permissions/table/{full_name}",
                runtime_uc,
            )
            assignments = permissions.get("privilege_assignments") or []
            assert any(
                item.get("principal") == runtime_subject
                and "SELECT" in (item.get("privileges") or [])
                for item in assignments
            ), assignments
        print(
            "OK platform UC tables verified "
            + ", ".join(fully_qualified)
            + " with governance properties and runtime SELECT grants"
        )

        step = "record post-deployment trust observation"
        observed = iso_now()
        api(
            args.api_url,
            "POST",
            "/api/v1/trust/snapshots",
            builder,
            {
                "assetId": orders_asset_id,
                "observedAt": observed,
                "lastSuccessfulRun": observed,
                "sourceSystem": "control-plane-e2e-platform-uc",
                "qualityStatus": "passing",
                "healthStatus": "healthy",
                "runtimeUpstream": [raw_asset_id],
                "metadata": {"deploymentId": apply_deployment_id, "table": fully_qualified[1]},
            },
            expected={201},
        )
        trust_card = api(
            args.api_url,
            "GET",
            f"/api/v1/catalog/assets/{orders_asset_id}",
            deployer,
        )
        assert trust_card["trustStatus"] == "trusted", trust_card
        assert trust_card["freshnessStatus"] == "fresh", trust_card
        print("OK catalog trust card trusted with fresh platform observation")

        step = "request rollback and approve"
        rollback_request = api(
            args.api_url,
            "POST",
            f"/api/v1/workspaces/{workspace_id}/deployments",
            deployer,
            {"action": "rollback", "rationale": "rip down deployed resources"},
            expected={202},
        )
        rollback_deployment_id = str(rollback_request["id"])
        rollback_awaiting = poll_deployment(
            args.api_url,
            rollback_deployment_id,
            deployer,
            target_statuses={"awaiting_approval"},
            timeout=args.timeout,
            action="rollback approval wait",
        )
        rollback_task = find_and_complete_task(
            args.api_url,
            rollback_deployment_id,
            approver,
            decision="approve",
            rationale="approve rollback and teardown",
            timeout=args.timeout,
            expected_plan_hash=rollback_awaiting.get("planHash"),
        )
        rolled_back = poll_deployment(
            args.api_url,
            rollback_deployment_id,
            deployer,
            target_statuses={"rolled_back"},
            timeout=args.timeout,
            action="rollback",
        )
        assert rollback_task["status"] == "completed"
        print(
            f"OK rollback {rollback_deployment_id} rolled_back "
            f"hash={rolled_back.get('planHash')}"
        )

        step = "verify rollback removed platform tables"
        for full_name in fully_qualified:
            status, payload = http(
                "GET",
                f"{args.uc_url}/api/2.1/unity-catalog/tables/{full_name}",
                token=runtime_uc,
            )
            if status != 404:
                raise StepError(
                    f"table {full_name} still present after rollback (HTTP {status})"
                )
        namespaces_status, namespaces_payload = http(
            "GET",
            f"{args.uc_url}/api/2.1/unity-catalog/iceberg/v1/catalogs/{args.catalog}/namespaces?warehouse={args.catalog}",
            token=runtime_uc,
        )
        if namespaces_status == 200 and isinstance(namespaces_payload, dict):
            listed = [item[0] for item in namespaces_payload.get("namespaces", []) if item]
            if args.schema in listed:
                raise StepError(
                    f"namespace {args.schema!r} still present after rollback"
                )
        print("OK platform UC tables removed and empty namespace cleaned up")

        if args.keep:
            print(f"E2E-KEEP project={project_id} workspace={workspace_id}")
        else:
            step = "delete project metadata"
            status, payload = http(
                "DELETE",
                f"{args.api_url}/api/v1/projects/{project_id}",
                token=builder,
            )
            expect(status, {204}, payload, "delete project")
            status, _ = http(
                "GET",
                f"{args.api_url}/api/v1/projects/{project_id}/workspaces",
                token=builder,
            )
            if status != 404:
                raise StepError("deleted project still returned workspaces")
            created = False
            print(f"OK project metadata deleted {project_id}")

        print(
            "E2E-OK "
            + json.dumps(
                {
                    "project": args.project,
                    "workspace": args.workspace,
                    "schema": args.schema,
                    "planHash": plan_deployment.get("planHash"),
                    "applyDeployment": apply_deployment_id,
                    "rollbackDeployment": rollback_deployment_id,
                },
                sort_keys=True,
            )
        )
        return 0
    except StepError as exc:
        print(f"E2E-FAILED step={step} error={exc}", file=sys.stderr)
        if created and project_id:
            print(
                f"Project {project_id} retained for inspection; roll back/delete via the API or UI.",
                file=sys.stderr,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
