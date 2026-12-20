#!/usr/bin/env python3
"""Live Phase E dual-workflow drill (DP-T-013/DP-T-014).

Exercises the complete Git/platform boundary:
  1. Control-plane UI proposal -> Forgejo branch/commit/PR -> merge ->
     Woodpecker pipeline -> platform Deployment API -> develop UC table.
  2. IDE-style direct Forgejo PR/merge -> Woodpecker pipeline -> Deployment API
     -> updated environment resource.
  3. UI-managed control-plane project versions + separation-of-duties approval
     promoting develop -> uat -> production through the platform Deployment API,
     with rollback and cleanup.

Temporary project metadata, tables and repositories are cleaned up; tokens and
credentials are never printed.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA_PLATFORM = Path(
    os.environ.get("DATA_PLATFORM_DIR", str(ROOT.parent / "data-platform"))
).resolve()
API_URL = os.environ.get("CONTROL_PLANE_API_URL", "http://127.0.0.1:8100")
FORGE_URL = os.environ.get("FORGEJO_URL", "http://127.0.0.1:13030")
WP_URL = os.environ.get("WOODPECKER_URL", "http://127.0.0.1:13032")
DEPLOYMENT_URL = os.environ.get(
    "PLATFORM_DEPLOYMENT_URL", "http://127.0.0.1:8206"
)
UC_URL = os.environ.get("UC_URL", "http://127.0.0.1:18080")
DEX_URL = os.environ.get("DEX_URL", "http://127.0.0.1:5556")
FORGE_REPO = "gitci-admin/demo-project"
RESULT_PATH = ROOT / "build" / "git-e2e.json"


def _load_script(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


E2E = _load_script(ROOT / "scripts" / "control-plane-e2e.py", "control_plane_e2e")
DP_GITCI = _load_script(DATA_PLATFORM / "scripts" / "gitci_e2e.py", "dp_gitci_e2e")


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def _forge_token() -> str:
    env_path = ROOT / "iac" / ".env"
    values = _read_env(env_path)
    token = values.get("GIT_FORGEJO_TOKEN", "").strip()
    if token and token != "change-me-forgejo-token":
        return token
    admin = values.get("FORGEJO_ADMIN_USER", "gitci-admin")
    result = DP_GITCI.compose(
        "exec",
        "-T",
        "-u",
        "git",
        "forgejo",
        "/usr/local/bin/forgejo",
        "--work-path",
        "/data/gitea",
        "--config",
        "/data/gitea/conf/app.ini",
        "admin",
        "user",
        "generate-access-token",
        "--username",
        admin,
        "--token-name",
        f"control-plane-{uuid.uuid4().hex[:8]}",
        "--scopes",
        "all",
        "--raw",
    )
    token = result.stdout.strip().splitlines()[-1].strip()
    lines = [
        line
        for line in env_path.read_text().splitlines()
        if not line.startswith("GIT_FORGEJO_TOKEN=")
    ]
    lines.append(f"GIT_FORGEJO_TOKEN={token}")
    env_path.write_text("\n".join(lines) + "\n")
    # Recreate API so the new provider token is loaded.
    DP_GITCI.compose("up", "-d", "--force-recreate", "api")
    wait_api()
    return token


def wait_api() -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if requests.get(f"{API_URL}/ready", timeout=3).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    raise RuntimeError("control-plane API did not become ready")


def api(
    method: str,
    path: str,
    *,
    token: str,
    body: Any | None = None,
    expected: set[int] = {200, 201, 202},
) -> tuple[int, Any]:
    status, payload = E2E.http(
        method, f"{API_URL}{path}", token=token, json_body=body
    )
    if status not in expected:
        raise RuntimeError(
            f"control-plane {method} {path} failed: HTTP {status} {str(payload)[:400]}"
        )
    return status, payload


def forge_api(
    token: str, method: str, path: str, *, body: Any | None = None
) -> Any:
    response = requests.request(
        method,
        f"{FORGE_URL}/api/v1{path}",
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/json",
        },
        json=body,
        timeout=20,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Forgejo {method} {path} failed: HTTP {response.status_code}: {response.text[:300]}"
        )
    if not response.content:
        return {}
    return response.json()


def uc_table_exists(schema: str, table: str) -> bool:
    admin_token = (
        __import__("subprocess")
        .check_output(
            ["docker", "exec", "data-platform-unitycatalog-1", "cat", "etc/conf/token.txt"]
        )
        .decode()
        .strip()
    )
    response = requests.get(
        f"{UC_URL}/api/2.1/unity-catalog/tables/platform.{schema}.{table}",
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=10,
    )
    return response.status_code == 200


def wait_table(schema: str, table: str, *, expect: bool = True, timeout: float = 240.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if uc_table_exists(schema, table) is expect:
            return
        time.sleep(3)
    raise RuntimeError(
        f"Unity Catalog table platform.{schema}.{table} did not become "
        f"{'present' if expect else 'absent'}"
    )


def platform_token() -> str:
    values = _read_env(DATA_PLATFORM / "compose" / ".env")
    secret = values.get(
        "DEX_WOODPECKER_DEMO_CLIENT_SECRET", "change-me-woodpecker-demo"
    )
    response = requests.post(
        f"{DEX_URL}/token",
        data={
            "grant_type": "client_credentials",
            "client_id": "woodpecker-demo",
            "client_secret": secret,
            "scope": "openid",
        },
        timeout=15,
    )
    if response.status_code != 200:
        raise RuntimeError("platform deployment token request failed")
    return str(response.json()["access_token"])


def rollback_platform_environment(environment: str, project_id: str, workspace: str) -> None:
    token = platform_token()
    for attempt in range(6):
        response = requests.post(
            f"{DEPLOYMENT_URL}/api/v1/environments/{environment}/deployments",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "projectId": project_id,
                "workspaceId": workspace,
                "action": "rollback",
                "source": {
                    "provider": "forgejo",
                    "repository": FORGE_REPO,
                },
                "idempotencyKey": f"git-e2e-cleanup-{environment}-{attempt}-{uuid.uuid4().hex[:8]}",
            },
            timeout=60,
        )
        if response.status_code != 201:
            break


def wait_woodpecker_commit_status(
    wp_token: str, repo_id: int, commit: str, *, timeout: float = 300.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = requests.get(
            f"{WP_URL}/api/repos/{repo_id}/pipelines",
            headers={"Authorization": f"Bearer {wp_token}"},
            timeout=15,
        )
        if response.status_code == 200:
            matching = [
                item
                for item in response.json()
                if str(item.get("commit", "")) == commit
            ]
            if matching:
                latest = sorted(matching, key=lambda item: int(item.get("number", 0)))[-1]
                if str(latest.get("status", "")).lower() in (
                    "success",
                    "failure",
                    "error",
                    "killed",
                ):
                    return latest
        time.sleep(3)
    raise RuntimeError(f"Woodpecker pipeline for commit {commit[:8]} timed out")


def create_git_project(alice: str) -> dict[str, Any]:
    name = f"cp-git-e2e-{uuid.uuid4().hex[:6]}"
    _, project = api(
        "POST",
        "/api/v1/projects",
        token=alice,
        body={
            "name": name,
            "owner": "git-e2e-team",
            "projectProfile": "viewer",
            "description": "Control-plane Git proposal e2e project",
            "deliveryMode": "git-managed",
        },
    )
    project_id = project["id"]
    _, workspace = api(
        "POST",
        f"/api/v1/projects/{project_id}/workspaces",
        token=alice,
        body={
            "name": "develop",
            "environment": "develop",
            "logicalIsolation": True,
        },
    )
    asset = E2E.build_asset(
        asset_id="ui-orders-db",
        name="UI Orders Database",
        workspace_id=workspace["id"],
        owner="git-e2e-team",
        contract="CONTRACT-GIT-E2E-UI",
        schema="git_e2e_ui",
        table="orders",
        catalog="platform",
        service_principal="product-orders-deploy",
    )
    api(
        "POST",
        f"/api/v1/workspaces/{workspace['id']}/assets",
        token=alice,
        body=asset,
    )
    _, bound = api(
        "PUT",
        f"/api/v1/projects/{project_id}/repository",
        token=alice,
        body={
            "provider": "forgejo",
            "repository": FORGE_REPO,
            "manifestPath": "project.yaml",
            "defaultBranch": "main",
            "credentialsRef": "secret://control-plane/git/forgejo/token",
            "deliveryMode": "git-managed",
        },
    )
    assert bound["deliveryMode"] == "git-managed"
    return project


def create_ui_project(alice: str) -> dict[str, Any]:
    name = f"cp-ui-e2e-{uuid.uuid4().hex[:6]}"
    _, project = api(
        "POST",
        "/api/v1/projects",
        token=alice,
        body={
            "name": name,
            "owner": "ui-e2e-team",
            "projectProfile": "viewer",
            "description": "Control-plane UI-managed promotion e2e project",
            "deliveryMode": "ui-managed",
        },
    )
    project_id = project["id"]
    _, workspace = api(
        "POST",
        f"/api/v1/projects/{project_id}/workspaces",
        token=alice,
        body={
            "name": "production",
            "environment": "production",
            "logicalIsolation": True,
        },
    )
    asset = E2E.build_asset(
        asset_id="ui-promo-db",
        name="UI Promotion Database",
        workspace_id=workspace["id"],
        owner="ui-e2e-team",
        contract="CONTRACT-UI-E2E",
        schema="ui_e2e_promo",
        table="orders",
        catalog="platform",
        service_principal="product-orders-deploy",
    )
    api(
        "POST",
        f"/api/v1/workspaces/{workspace['id']}/assets",
        token=alice,
        body=asset,
    )
    return project


def main() -> int:
    created_projects: list[tuple[str, str]] = []
    git_project_id = ""
    ui_project_id = ""
    try:
        # Ensure the platform Git/CI testbed, demo repo and deployment API are ready.
        sys.path.insert(0, str(DATA_PLATFORM / "scripts"))
        DP_GITCI.main()
        forge_token = _forge_token()
        wait_api()
        alice = E2E.dex_password_token(DEX_URL, "alice@data-platform.local")
        carol = E2E.dex_password_token(DEX_URL, "carol@data-platform.local")
        dp_env = DP_GITCI.load_env()
        admin = DP_GITCI.load_env().get("FORGEJO_ADMIN_USER", "gitci-admin")
        password = dp_env.get("FORGEJO_ADMIN_PASSWORD", "change-me-forgejo-admin")
        wp_token = DP_GITCI.oauth_login_woodpecker(admin, password)
        repo_info = forge_api(forge_token, "GET", f"/repos/{FORGE_REPO}")
        repo_id = int(repo_info["id"])
        branch = forge_api(
            forge_token, "GET", f"/repos/{FORGE_REPO}/branches/main"
        )
        base_commit = str(branch["commit"]["id"])

        # Workflow 1: control-plane UI proposal -> PR -> merge -> pipeline -> platform API.
        git_project = create_git_project(alice)
        git_project_id = git_project["id"]
        created_projects.append((git_project_id, git_project["name"]))
        _, proposal = api(
            "POST",
            f"/api/v1/projects/{git_project_id}/proposals",
            token=alice,
            body={
                "title": "UI design: publish orders database",
                "body": "Authored from the control-plane design surface",
                "base": "main",
                "baseCommitSha": base_commit,
            },
        )
        assert proposal["pullRequestNumber"]
        forge_api(
            forge_token,
            "POST",
            f"/repos/{FORGE_REPO}/pulls/{proposal['pullRequestNumber']}/merge",
            body={"Do": "merge"},
        )
        deadline = time.monotonic() + 300
        refreshed = proposal
        while time.monotonic() < deadline:
            _, refreshed = api(
                "GET",
                f"/api/v1/projects/{git_project_id}/proposals/{proposal['id']}",
                token=alice,
            )
            if refreshed.get("pipelineStatus") == "success":
                break
            time.sleep(4)
        if refreshed.get("pipelineStatus") != "success":
            raise RuntimeError(
                f"UI proposal pipeline did not succeed: {refreshed.get('pipelineStatus')}"
            )
        wait_table("dev_git_e2e_ui", "orders")
        print(
            f"OK workflow1 UI proposal PR#{proposal['pullRequestNumber']} "
            f"commit={proposal['commitSha'][:8]} table=platform.dev_git_e2e_ui.orders"
        )

        # Workflow 2: IDE-style direct branch/PR/merge -> pipeline -> platform API.
        main_file = requests.get(
            f"{FORGE_URL}/api/v1/repos/{FORGE_REPO}/raw/project.yaml",
            params={"ref": "main"},
            headers={"Authorization": f"token {forge_token}"},
            timeout=20,
        )
        if main_file.status_code != 200:
            raise RuntimeError("could not read project.yaml from Forgejo")
        manifest = yaml.safe_load(main_file.text)
        for workspace in manifest["spec"]["workspaces"]:
            for asset in workspace["assets"]:
                if asset.get("id") == "ui-orders-db":
                    asset["configuration"]["table"] = "orders_v2"
        ide_branch = f"ide/orders-v2-{uuid.uuid4().hex[:6]}"
        forge_api(
            forge_token,
            "POST",
            f"/repos/{FORGE_REPO}/branches",
            body={"new_branch_name": ide_branch, "old_branch_name": "main"},
        )
        contents = requests.get(
            f"{FORGE_URL}/api/v1/repos/{FORGE_REPO}/contents/project.yaml",
            params={"ref": "main"},
            headers={"Authorization": f"token {forge_token}"},
            timeout=20,
        ).json()
        updated_yaml = yaml.safe_dump(manifest, sort_keys=False)
        commit_result = forge_api(
            forge_token,
            "PUT",
            f"/repos/{FORGE_REPO}/contents/project.yaml",
            body={
                "content": base64.b64encode(updated_yaml.encode("utf-8")).decode("ascii"),
                "message": "IDE edit: move orders to orders_v2",
                "branch": ide_branch,
                "sha": contents["sha"],
            },
        )
        ide_commit = str(commit_result["commit"]["sha"])
        ide_pr = forge_api(
            forge_token,
            "POST",
            f"/repos/{FORGE_REPO}/pulls",
            body={
                "title": "IDE edit: orders_v2",
                "body": "Committed outside the control plane",
                "head": ide_branch,
                "base": "main",
            },
        )
        forge_api(
            forge_token,
            "POST",
            f"/repos/{FORGE_REPO}/pulls/{ide_pr['number']}/merge",
            body={"Do": "merge"},
        )
        merged = forge_api(
            forge_token,
            "GET",
            f"/repos/{FORGE_REPO}/pulls/{ide_pr['number']}",
        )
        merge_commit = str(
            merged.get("merge_commit_sha")
            or merged.get("merged_commit_id")
            or merged.get("head", {}).get("sha")
            or ide_commit
        )
        pipeline = wait_woodpecker_commit_status(wp_token, repo_id, merge_commit)
        if str(pipeline.get("status", "")).lower() != "success":
            raise RuntimeError(f"IDE pipeline did not succeed: {pipeline.get('status')}")
        wait_table("dev_git_e2e_ui", "orders_v2")
        print(
            f"OK workflow2 IDE PR#{ide_pr['number']} pipeline={pipeline['number']} "
            "table=platform.dev_git_e2e_ui.orders_v2"
        )

        # Workflow 3: UI-managed versions + promotion develop -> uat -> production.
        ui_project = create_ui_project(alice)
        ui_project_id = ui_project["id"]
        created_projects.append((ui_project_id, ui_project["name"]))
        _, version = api(
            "POST",
            f"/api/v1/projects/{ui_project_id}/versions",
            token=alice,
            body={"sourceEnvironment": "develop", "rationale": "initial UI-managed version"},
        )
        version_name = version["version"]
        promoted_envs = []
        for environment, prefix in (
            ("develop", "dev"),
            ("uat", "uat"),
            ("production", "prod"),
        ):
            _, promotion = api(
                "POST",
                f"/api/v1/projects/{ui_project_id}/promotions",
                token=alice,
                body={
                    "version": version_name,
                    "environment": environment,
                    "sourceEnvironment": "develop",
                    "action": "apply",
                    "rationale": f"promote {version_name} to {environment}",
                },
            )
            assert promotion["status"] == "pending_approval"
            _, applied = api(
                "POST",
                f"/api/v1/projects/{ui_project_id}/promotions/{promotion['id']}/approve",
                token=carol,
                body={"rationale": f"approved {environment} promotion"},
            )
            if applied.get("status") != "applied":
                raise RuntimeError(
                    f"promotion to {environment} failed: {applied.get('status')} {applied.get('error')}"
                )
            wait_table(f"{prefix}_ui_e2e_promo", "orders")
            promoted_envs.append(environment)
            print(
                f"OK workflow3 promotion {version_name}->{environment} "
                f"table=platform.{prefix}_ui_e2e_promo.orders"
            )
        # Roll back production through approval and verify removal.
        _, rollback_request = api(
            "POST",
            f"/api/v1/projects/{ui_project_id}/promotions",
            token=alice,
            body={
                "environment": "production",
                "action": "rollback",
                "rationale": "rollback production UI promotion",
            },
        )
        _, rolled = api(
            "POST",
            f"/api/v1/projects/{ui_project_id}/promotions/{rollback_request['id']}/approve",
            token=carol,
            body={"rationale": "approved production rollback"},
        )
        if rolled.get("status") != "rolled_back":
            raise RuntimeError(f"production rollback failed: {rolled.get('status')}")
        wait_table("prod_ui_e2e_promo", "orders", expect=False, timeout=60)
        print("OK workflow3 production rollback removed table")

        # Audit closure: governance events present and no secret references/values.
        _, audit_payload = api("GET", "/api/v1/audit/events?limit=200", token=carol)
        actions = {event["action"] for event in audit_payload["events"]}
        for required in (
            "git.repository.bound",
            "git.proposal.created",
            "project.version.created",
            "project.promotion.requested",
            "project.promotion.approved",
        ):
            if required not in actions:
                raise RuntimeError(f"missing audit action {required}")
        serialized = json.dumps(audit_payload)
        if "change-me-" in serialized or "secret://" in serialized:
            raise RuntimeError("secret-like value leaked into audit events")

        RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(
            json.dumps(
                {
                    "workflow1": {
                        "projectId": git_project_id,
                        "pullRequest": proposal["pullRequestNumber"],
                        "commit": proposal["commitSha"],
                        "table": "platform.dev_git_e2e_ui.orders",
                    },
                    "workflow2": {
                        "pullRequest": ide_pr["number"],
                        "pipeline": pipeline["number"],
                        "commit": merge_commit,
                        "table": "platform.dev_git_e2e_ui.orders_v2",
                    },
                    "workflow3": {
                        "projectId": ui_project_id,
                        "version": version_name,
                        "environments": promoted_envs,
                        "rollbackEnvironment": "production",
                    },
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        print("GIT-E2E-OK")
        return 0
    except Exception as exc:  # noqa: BLE001 - never print credentials
        print(f"GIT-E2E-FAILED {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        # Roll back platform environment deployments for the demo project and
        # clean up temporary control-plane projects/tables.
        try:
            if git_project_id:
                for environment in ("develop", "uat", "production"):
                    rollback_platform_environment(
                        environment, "demo-project", "demo-workspace"
                    )
        except Exception:  # noqa: BLE001
            pass
        try:
            alice = E2E.dex_password_token(DEX_URL, "alice@data-platform.local")
            carol = E2E.dex_password_token(DEX_URL, "carol@data-platform.local")
            if ui_project_id:
                for environment in ("production", "uat", "develop"):
                    status, promotion = E2E.http(
                        "POST",
                        f"{API_URL}/api/v1/projects/{ui_project_id}/promotions",
                        token=alice,
                        json_body={
                            "environment": environment,
                            "action": "rollback",
                            "rationale": f"e2e cleanup rollback {environment}",
                        },
                    )
                    if status == 201 and isinstance(promotion, dict):
                        E2E.http(
                            "POST",
                            f"{API_URL}/api/v1/projects/{ui_project_id}/promotions/{promotion['id']}/approve",
                            token=carol,
                            json_body={"rationale": "e2e cleanup rollback approval"},
                        )
            for project_id, _name in reversed(created_projects):
                E2E.http(
                    "DELETE",
                    f"{API_URL}/api/v1/projects/{project_id}",
                    token=alice,
                )
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    raise SystemExit(main())
