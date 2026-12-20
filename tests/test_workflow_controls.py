from __future__ import annotations

import pytest

from control_plane.core.errors import ConflictError, DomainError, NotFoundError, ValidationError
from tests.test_workflows import make_service, principal


def seed_deployment(repo, *, profile="viewer", initiator="deployer-user", action="apply"):
    project = repo.create_project(
        {"name": f"wf-{profile}-{initiator}", "owner": "team", "projectProfile": profile}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": action,
            "status": "queued",
            "initiator": initiator,
            "executedAs": initiator,
            "initiatorKind": "user",
            "executedAsKind": "user",
            "rationale": "rollout",
        },
    )
    repo.create_deployment_job(
        deployment["id"], workspace["id"], action, status="awaiting_approval"
    )
    return project, workspace, deployment


def test_task_plan_binding_visibility_approval_and_instance_lifecycle(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    viewer = principal("viewer", ["platform-viewers"])
    product = principal(
        "product-orders-deploy", ["product-deployers"], kind="service_principal"
    )
    service.deploy_bundled_definitions(approver)
    project, workspace, deployment = seed_deployment(repo)

    started = service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
        executed_as=product,
        plan_hash="p" * 64,
        plan_summary="apply plan for ws: 1 create",
        gate_result={"allowed": True, "reasons": [], "warnings": ["health degraded"]},
    )
    instance = repo.get_workflow_instance(started["processInstanceId"])
    assert instance["metadata"]["planHash"] == "p" * 64
    assert instance["metadata"]["planSummary"] == "apply plan for ws: 1 create"
    assert instance["metadata"]["gateAllowed"] is True
    assert instance["metadata"]["gateWarnings"] == ["health degraded"]

    tasks = service.list_tasks(approver)
    assert len(tasks) == 1
    task = tasks[0]
    assert task["planHash"] == "p" * 64
    assert task["planSummary"] == "apply plan for ws: 1 create"
    assert task["gateAllowed"] is True
    assert task["gateReasons"] == []
    assert task["gateWarnings"] == ["health degraded"]
    assert service.list_tasks(deployer) == []
    assert service.list_tasks(viewer) == []

    completed = service.complete_task(
        approver,
        task["taskId"],
        decision="approve",
        rationale="plan reviewed",
    )
    assert completed["status"] == "completed"
    approvals = repo.get_deployment_approvals(deployment["id"])
    assert len(approvals) == 1
    assert approvals[0]["planHash"] == "p" * 64
    assert approvals[0]["decision"] == "approved"
    assert repo.get_workflow_instance(started["processInstanceId"])["status"] == "approved"
    assert repo.list_deployment_jobs(deployment["id"])[0]["status"] == "queued"
    assert any(
        event["action"] == "workflow.task.completed"
        and event["metadata"]["planHash"] == "p" * 64
        for event in store.list_recent()
    )

    results = service.process_external_tasks(
        worker_principal=product,
        executed_as=product,
        topic="deployment-apply",
        worker_id="worker-1",
        handler=lambda job: {"applied": True, "deploymentStatus": "applied"},
    )
    assert results[0]["status"] == "completed"
    assert repo.get_workflow_instance(started["processInstanceId"])["status"] == "completed"


def test_decisions_require_rationale_and_self_approval_fails_at_completion(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    service.deploy_bundled_definitions(approver)
    project, workspace, deployment = seed_deployment(repo, initiator="approver")
    service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
        plan_hash="p" * 64,
    )
    task = service.list_tasks(approver)[0]
    with pytest.raises(ValidationError):
        service.complete_task(
            approver, task["taskId"], decision="approve", rationale="   "
        )
    with pytest.raises(ValidationError):
        service.complete_task(
            approver, task["taskId"], decision="reject", rationale=""
        )
    assert fake.tasks[task["taskId"]]["status"] == "open"
    assert repo.get_deployment_approvals(deployment["id"]) == []

    with pytest.raises(DomainError) as exc:
        service.complete_task(
            approver,
            task["taskId"],
            decision="approve",
            rationale="self approved",
        )
    assert exc.value.status_code == 409
    assert exc.value.code == "separation_of_duties_violation"
    assert fake.tasks[task["taskId"]]["status"] == "open"
    assert repo.get_deployment_approvals(deployment["id"]) == []
    denied = [
        event
        for event in store.list_recent()
        if event["action"] == "workflow.task.failed"
        and event["outcome"] == "denied"
    ]
    assert denied


def test_task_visibility_is_project_and_candidate_scoped_and_auth_required(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    admin = principal("admin", ["platform-admins"])
    deployer = principal("deployer-user", ["product-deployers"])
    service.deploy_bundled_definitions(approver)

    project_ok, workspace_ok, dep_ok = seed_deployment(repo, profile="viewer")
    project_private, workspace_private, dep_private = seed_deployment(
        repo, profile="builder", initiator="other-deployer"
    )
    service.start_approval_workflow(
        deployer,
        deployment_id=dep_ok["id"],
        workspace_id=workspace_ok["id"],
        requested_action="apply",
        rationale="readable",
        plan_hash="p" * 64,
    )
    service.start_approval_workflow(
        deployer,
        deployment_id=dep_private["id"],
        workspace_id=workspace_private["id"],
        requested_action="apply",
        rationale="private",
        plan_hash="q" * 64,
    )
    visible = service.list_tasks(approver)
    assert [item["deploymentId"] for item in visible] == [dep_ok["id"]]
    hidden_task = next(
        task
        for task in fake.tasks.values()
        if task["processInstanceId"] != visible[0]["processInstanceId"]
    )
    with pytest.raises(NotFoundError):
        service.complete_task(
            approver, hidden_task["id"], decision="approve", rationale="should fail"
        )
    # Admin sees both tasks; a task without candidate groups is hidden from non-admin.
    assert len(service.list_tasks(admin)) == 2
    fake.tasks[visible[0]["taskId"]]["candidateGroups"] = []
    assert service.list_tasks(approver) == []


def test_claim_unclaim_conflict_and_audit(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    other_approver = principal("approver-two", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    service.deploy_bundled_definitions(approver)
    project, workspace, deployment = seed_deployment(repo)
    service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
        plan_hash="p" * 64,
    )
    task = service.list_tasks(approver)[0]
    claimed = service.claim_task(approver, task["taskId"])
    assert claimed["status"] == "claimed"
    assert claimed["assignee"] == "approver"
    assert fake.tasks[task["taskId"]]["assignee"] == "approver"
    with pytest.raises(ConflictError) as exc:
        service.claim_task(other_approver, task["taskId"])
    assert exc.value.status_code == 409
    with pytest.raises(DomainError) as forbidden:
        service.unclaim_task(other_approver, task["taskId"])
    assert forbidden.value.status_code == 403
    unclaimed = service.unclaim_task(approver, task["taskId"])
    assert unclaimed["status"] == "open"
    assert unclaimed.get("assignee") is None
    assert fake.tasks[task["taskId"]]["assignee"] is None
    actions = [event["action"] for event in store.list_recent()]
    assert "workflow.task.claimed" in actions
    assert "workflow.task.unclaimed" in actions
    completed = service.complete_task(
        approver, task["taskId"], decision="approve", rationale="reviewed"
    )
    assert completed["status"] == "completed"


def test_rejection_marks_workflow_instance_rejected(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    service.deploy_bundled_definitions(approver)
    project, workspace, deployment = seed_deployment(repo)
    started = service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
        plan_hash="p" * 64,
    )
    task = service.list_tasks(approver)[0]
    service.complete_task(
        approver, task["taskId"], decision="reject", rationale="bad plan"
    )
    assert repo.get_workflow_instance(started["processInstanceId"])["status"] == "rejected"
