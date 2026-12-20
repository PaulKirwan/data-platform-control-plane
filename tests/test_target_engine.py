from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.support import valid_manifest, valid_stream_asset
from tests.test_deployment_engine import (
    create_deployment,
    create_job,
    iso,
    make_engine,
    seed_workspace,
    worker_principal,
)


def _healthy_target(repo, *, kind="compose", capabilities=None, max_assets=None):
    data = {
        "name": f"target-{kind}-{max_assets}",
        "kind": kind,
        "region": "local",
        "capabilities": capabilities if capabilities is not None else ["database"],
        "healthStatus": "healthy",
        "healthCheckedAt": "2026-12-20T09:00:00Z",
        "quotas": {"maxAssets": max_assets} if max_assets is not None else {},
    }
    return repo.create_deployment_target(data)


def test_engine_enforces_target_health_capabilities_quotas_and_binds_plan_hash(repo):
    _imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, _broker, store, _captured = make_engine(repo)
    worker = worker_principal()

    unknown = _healthy_target(repo, kind="kubernetes")
    repo.update_deployment_target(unknown["id"], {"healthStatus": "unknown"})
    repo.update_workspace_target(workspace_id, unknown["id"])
    deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment, workspace_id)
    blocked = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert blocked["status"] == "failed"
    assert blocked["errorCode"] == "deployment_gate_blocked"
    blocked_event = [
        event for event in store.list_recent() if event["action"] == "deployment.gate.blocked"
    ][-1]
    assert any("healthy" in reason for reason in blocked_event["metadata"]["reasons"])
    assert fake_uc.writes == 0

    incapable = _healthy_target(repo, capabilities=["stream"])
    repo.update_workspace_target(workspace_id, incapable["id"])
    deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment, workspace_id)
    blocked = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert blocked["errorCode"] == "deployment_gate_blocked"
    assert any(
        "capabilit" in reason.lower()
        for event in store.list_recent()
        if event["action"] == "deployment.gate.blocked"
        for reason in event["metadata"]["reasons"]
    )

    quota = _healthy_target(repo, capabilities=["database"], max_assets=1)
    repo.update_workspace_target(workspace_id, quota["id"])
    deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment, workspace_id)
    blocked = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert blocked["errorCode"] == "deployment_gate_blocked"
    assert any(
        "quota" in reason.lower()
        for event in store.list_recent()
        if event["action"] == "deployment.gate.blocked"
        for reason in event["metadata"]["reasons"]
    )

    target = _healthy_target(repo, kind="compose", capabilities=["database"], max_assets=2)
    repo.update_workspace_target(workspace_id, target["id"])
    deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment, workspace_id)
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "planned"
    plan = repo.get_deployment_plan(deployment["id"])
    assert plan["deploymentTargetId"] == target["id"]
    planned_event = [
        event for event in store.list_recent() if event["action"] == "deployment.planned"
    ][-1]
    assert planned_event["metadata"]["deploymentTargetId"] == target["id"]
    assert planned_event["metadata"]["deploymentTargetKind"] == "compose"

    # Clearing the workspace pin changes the deterministic plan hash.
    repo.update_workspace_target(workspace_id, None)
    deployment_two = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment_two, workspace_id)
    planned_two = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned_two["planHash"] != planned["planHash"]
