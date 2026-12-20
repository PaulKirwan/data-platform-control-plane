from __future__ import annotations

from control_plane.identity.oidc import Principal
from tests.test_api_stage2 import auth, make_client
from tests.flowable_fake import FlowableFake


def seed_api_workflow(jwks, repo, token_factory, flowable):
    client, store = make_client(jwks, repo, flowable_fake=flowable)
    approver_tok = token_factory(subject="approver", kind="user", groups=["platform-approvers"])
    deployer_tok = token_factory(subject="deployer-user", kind="user", groups=["product-deployers"])
    viewer_tok = token_factory(subject="vic", kind="user", groups=["platform-viewers"])
    project = repo.create_project(
        {"name": "wf-api", "owner": "team", "projectProfile": "viewer"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "apply",
            "status": "queued",
            "initiator": "deployer-user",
            "executedAs": "product-orders-deploy",
            "rationale": "rollout",
        },
    )
    repo.create_deployment_job(deployment["id"], workspace["id"], "apply", status="awaiting_approval")
    repo.save_deployment_plan(
        deployment["id"],
        workspace["id"],
        {
            "planHash": "p" * 64,
            "steps": [{"stepId": "step-00", "assetId": "orders-db", "operation": "create"}],
            "gateResult": {"allowed": True, "reasons": [], "warnings": []},
            "summary": "apply plan for ws",
        },
    )
    repo.update_deployment(deployment["id"], planHash="p" * 64, summary="apply plan for ws")
    approver = Principal(
        subject="approver",
        kind="user",
        display_name="approver",
        groups=frozenset({"platform-approvers"}),
        audiences=frozenset({"control-plane"}),
    )
    workflow = client.app.state.workflow_service
    workflow.deploy_bundled_definitions(approver)
    start_agent = Principal(
        subject="deployer-user",
        kind="user",
        display_name="deployer-user",
        groups=frozenset({"product-deployers"}),
        audiences=frozenset({"control-plane"}),
    )
    started = workflow.start_approval_workflow(
        start_agent,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
        plan_hash="p" * 64,
        plan_summary="apply plan for ws",
        gate_result={"allowed": True, "reasons": [], "warnings": []},
    )
    return client, store, deployment, workspace, started, approver_tok, deployer_tok, viewer_tok


def test_workflow_task_plan_facts_claim_unclaim_approvals_and_history_api(
    jwks, repo, token_factory
):
    flowable = FlowableFake()
    (
        client,
        store,
        deployment,
        workspace,
        started,
        approver,
        deployer,
        viewer,
    ) = seed_api_workflow(jwks, repo, token_factory, flowable)

    tasks = client.get("/api/v1/workflows/tasks", headers=auth(approver))
    assert tasks.status_code == 200
    task = tasks.json()[0]
    assert task["planHash"] == "p" * 64
    assert task["planSummary"] == "apply plan for ws"
    assert task["gateAllowed"] is True
    task_id = task["taskId"]

    assert client.post(f"/api/v1/workflows/tasks/{task_id}/claim", headers=auth(deployer)).status_code == 403
    claimed = client.post(
        f"/api/v1/workflows/tasks/{task_id}/claim", headers=auth(approver)
    )
    assert claimed.status_code == 200
    assert claimed.json()["status"] == "claimed"
    assert claimed.json()["assignee"] == "approver"
    unclaimed = client.post(
        f"/api/v1/workflows/tasks/{task_id}/unclaim", headers=auth(approver)
    )
    assert unclaimed.status_code == 200
    assert unclaimed.json()["status"] == "open"

    missing_rationale = client.post(
        f"/api/v1/workflows/tasks/{task_id}/complete",
        headers=auth(approver),
        json={"decision": "approve"},
    )
    assert missing_rationale.status_code == 422
    completed = client.post(
        f"/api/v1/workflows/tasks/{task_id}/complete",
        headers=auth(approver),
        json={"decision": "approve", "rationale": "plan reviewed"},
    )
    assert completed.status_code == 200

    approvals = client.get(
        f"/api/v1/deployments/{deployment['id']}/approvals", headers=auth(deployer)
    )
    assert approvals.status_code == 200
    assert approvals.json()[0]["planHash"] == "p" * 64
    assert approvals.json()[0]["approverSubject"] == "approver"
    assert client.get(
        f"/api/v1/deployments/{deployment['id']}/approvals", headers=auth(viewer)
    ).status_code == 403
    assert client.get(
        "/api/v1/deployments/dep-missing/approvals", headers=auth(approver)
    ).status_code == 404

    instances = client.get(
        f"/api/v1/workflows/instances?deploymentId={deployment['id']}",
        headers=auth(deployer),
    )
    assert instances.status_code == 200
    assert instances.json()[0]["processInstanceId"] == started["processInstanceId"]
    assert instances.json()[0]["metadata"]["planHash"] == "p" * 64
    assert instances.json()[0]["status"] == "approved"
    assert client.get(
        f"/api/v1/workflows/instances/{started['processInstanceId']}",
        headers=auth(approver),
    ).status_code == 200
    assert client.get(
        "/api/v1/workflows/instances/proc-missing", headers=auth(approver)
    ).status_code == 404
    assert client.get(
        "/api/v1/workflows/instances", headers=auth(viewer)
    ).status_code == 403
    actions = [event["action"] for event in store.list_recent()]
    assert "workflow.task.claimed" in actions
    assert "workflow.task.unclaimed" in actions


def test_api_deployment_request_queues_plan_phase_without_starting_workflow(
    jwks, repo, token_factory
):
    flowable = FlowableFake()
    client, store = make_client(jwks, repo, flowable_fake=flowable)
    deployer = token_factory(subject="deployer-user", kind="user", groups=["product-deployers"])
    approver = token_factory(subject="approver", kind="user", groups=["platform-approvers"])
    project = repo.create_project(
        {"name": "queued-product", "owner": "team", "projectProfile": "viewer"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    response = client.post(
        f"/api/v1/workspaces/{workspace['id']}/deployments",
        headers=auth(deployer),
        json={"action": "apply", "rationale": "initial rollout"},
    )
    assert response.status_code == 202
    deployment = response.json()
    assert deployment["status"] == "queued"
    assert deployment.get("processInstanceId") is None
    assert deployment["initiatorKind"] == "user"
    job = repo.list_deployment_jobs(deployment["id"])[0]
    assert job["status"] == "queued"
    assert client.get("/api/v1/workflows/tasks", headers=auth(approver)).json() == []
    assert store.list_recent()[-1]["action"] == "deployment.requested"
