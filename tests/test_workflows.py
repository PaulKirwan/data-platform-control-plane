from __future__ import annotations

import httpx
import pytest

from control_plane.observability.audit import AuditRecorder, MemoryAuditStore
from control_plane.core.config import DEFAULT_PROFILES_PATH
from control_plane.core.errors import DomainError, ValidationError
from control_plane.governance.workflow.flowable import FlowableClient
from control_plane.identity.oidc import Principal
from control_plane.identity.profiles import load_profile_registry
from control_plane.identity.rbac import Authorizer
from control_plane.governance.workflow.service import WorkflowService
from tests.flowable_fake import FlowableFake


def principal(subject: str, groups: list[str], kind: str = "user") -> Principal:
    return Principal(
        subject=subject,
        kind=kind,
        display_name=subject,
        groups=frozenset(groups),
        audiences=frozenset({"control-plane"}),
    )


def make_service(repo):
    fake = FlowableFake()
    client = FlowableClient(
        process_api_url="http://flowable.test/process-api",
        external_api_url="http://flowable.test/external-job-api",
        username="admin",
        password="test-secret-password",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
    )
    store = MemoryAuditStore()
    audit = AuditRecorder(
        store,
        service="control-plane-api",
        environment="test",
        clock=lambda: "2026-12-19T12:00:00Z",
    )
    authorizer = Authorizer(load_profile_registry(DEFAULT_PROFILES_PATH))
    service = WorkflowService(
        repo,
        client,
        audit,
        authorizer=authorizer,
        service="control-plane-api",
        environment="test",
    )
    return service, fake, store


@pytest.fixture()
def deployment_context(repo):
    project = repo.create_project(
        {"name": "orders", "owner": "orders-team", "projectProfile": "viewer"}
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
            "rationale": "initial rollout",
        },
    )
    return repo, workspace, deployment


def test_deploy_bundled_definitions_records_versions_and_audit(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployed = service.deploy_bundled_definitions(approver)
    assert {item["processKey"] for item in deployed} == {
        "deployment-approval",
        "asset-lifecycle",
    }
    stored = repo.list_workflow_definitions()
    assert len(stored) == 2
    assert all(item["version"] == 1 for item in stored)
    assert all(len(item["checksum"]) == 64 for item in stored)
    events = store.list_recent()
    assert [event["action"] for event in events] == [
        "workflow.definition.deployed",
        "workflow.definition.deployed",
    ]
    assert events[0]["initiator"] == {"subject": "approver", "kind": "user"}
    assert events[0]["metadata"]["processDefinitionKey"] in {
        "deployment-approval",
        "asset-lifecycle",
    }
    assert fake.definitions


def test_deploy_fails_closed_when_engine_unavailable(repo):
    service, fake, store = make_service(repo)
    fake.down = True
    approver = principal("approver", ["platform-approvers"])
    with pytest.raises(DomainError) as exc:
        service.deploy_bundled_definitions(approver)
    assert exc.value.status_code == 503
    assert repo.list_workflow_definitions() == []
    assert store.list_recent()[-1]["action"] == "workflow.definition.deploy_failed"
    assert store.list_recent()[-1]["outcome"] == "failed"


def test_approval_workflow_end_to_end_human_task_and_external_apply(
    deployment_context
):
    repo, workspace, deployment = deployment_context
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    product_principal = principal(
        "product-orders-deploy", ["product-deployers"], kind="service_principal"
    )
    service.deploy_bundled_definitions(approver)

    started = service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="approved rollout",
        executed_as=product_principal,
        correlation_id="corr-workflow-1",
    )
    assert started["deployment"]["status"] == "awaiting_approval"
    assert started["deployment"]["processInstanceId"] == started["processInstanceId"]
    instance = repo.get_workflow_instance(started["processInstanceId"])
    assert instance["deploymentId"] == deployment["id"]
    assert instance["processDefinitionVersion"] == 1
    started_event = [
        e for e in store.list_recent() if e["action"] == "workflow.process.started"
    ][0]
    assert started_event["correlation_id"] == "corr-workflow-1"
    assert started_event["initiator"]["subject"] == "deployer-user"
    assert started_event["executed_as"]["subject"] == "product-orders-deploy"
    assert started_event["metadata"]["processDefinitionVersion"] == 1
    process = fake.processes[started["processInstanceId"]]
    assert process["variables"]["deploymentId"] == deployment["id"]
    assert process["variables"]["rationale"] == "approved rollout"

    # Only approvers with the candidate profile see the human task.
    approver_tasks = service.list_tasks(approver)
    assert len(approver_tasks) == 1
    task = approver_tasks[0]
    assert task["deploymentId"] == deployment["id"]
    assert task["workspaceId"] == workspace["id"]
    assert task["candidateProfiles"] == ["approver"]
    assert task["processDefinitionVersion"] == 1
    assert task["status"] == "open"
    assert service.list_tasks(deployer) == []

    with pytest.raises(ValidationError):
        service.complete_task(
            approver,
            task["taskId"],
            decision="reject",
            rationale="",
            correlation_id="corr-reject-empty",
        )
    assert fake.tasks[task["taskId"]]["status"] == "open"

    completed = service.complete_task(
        approver,
        task["taskId"],
        decision="approve",
        rationale="plan reviewed",
        correlation_id="corr-task-1",
    )
    assert completed["status"] == "completed"
    assert completed["deploymentId"] == deployment["id"]
    task_event = [
        e for e in store.list_recent() if e["action"] == "workflow.task.completed"
    ][0]
    assert task_event["rationale"] == "plan reviewed"
    assert task_event["metadata"]["decision"] == "approve"
    assert task_event["metadata"]["processDefinitionVersion"] == 1

    seen_jobs: list[dict] = []

    def apply_handler(job: dict) -> dict:
        seen_jobs.append(job)
        assert job["deploymentId"] == deployment["id"]
        assert job["topic"] == "deployment-apply"
        return {"applied": True}

    results = service.process_external_tasks(
        worker_principal=product_principal,
        executed_as=product_principal,
        topic="deployment-apply",
        worker_id="deployer-worker-1",
        handler=apply_handler,
        correlation_id="corr-apply-1",
    )
    assert len(results) == 1
    assert seen_jobs and seen_jobs[0]["processInstanceId"] == started["processInstanceId"]
    assert results[0]["status"] == "completed"
    deployment_after = repo.get_deployment(deployment["id"])
    assert deployment_after["status"] == "applied"
    external_event = [
        e
        for e in store.list_recent()
        if e["action"] == "workflow.external_task.completed"
    ][0]
    assert external_event["correlation_id"] == "corr-apply-1"
    assert external_event["initiator"] == {
        "subject": "product-orders-deploy",
        "kind": "service_principal",
    }
    assert external_event["executed_as"] == external_event["initiator"]
    assert external_event["metadata"]["deploymentId"] == deployment["id"]
    assert fake.processes[started["processInstanceId"]]["status"] == "completed"


def test_rejecting_task_fails_deployment_and_completion_requires_visible_task(
    deployment_context
):
    repo, workspace, deployment = deployment_context
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    service.deploy_bundled_definitions(approver)
    started = service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
    )
    task = service.list_tasks(approver)[0]
    rejected = service.complete_task(
        approver,
        task["taskId"],
        decision="reject",
        rationale="quality gate failed",
    )
    assert rejected["status"] == "completed"
    assert repo.get_deployment(deployment["id"])["status"] == "failed"
    assert fake.processes[started["processInstanceId"]]["status"] == "rejected"
    assert fake.processes[started["processInstanceId"]]["variables"]["approved"] is False
    reject_event = [
        e for e in store.list_recent() if e["action"] == "workflow.task.completed"
    ][-1]
    assert reject_event["metadata"]["decision"] == "reject"


def test_workflow_start_outage_fails_closed_without_approval(repo):
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    service.deploy_bundled_definitions(approver)
    project = repo.create_project(
        {"name": "downtime", "owner": "team", "projectProfile": "builder"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "prod", "environment": "production", "logicalIsolation": True},
    )
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "apply",
            "status": "queued",
            "initiator": "deployer",
            "executedAs": "product-deployer",
        },
    )
    fake.down = True
    deployer = principal("deployer-user", ["product-deployers"])
    with pytest.raises(DomainError) as exc:
        service.start_approval_workflow(
            deployer,
            deployment_id=deployment["id"],
            workspace_id=workspace["id"],
            requested_action="apply",
            rationale="outage test",
        )
    assert exc.value.status_code == 503
    assert repo.get_deployment(deployment["id"])["status"] == "failed"
    failed_event = [
        e for e in store.list_recent() if e["action"] == "workflow.process.failed"
    ][0]
    assert failed_event["outcome"] == "failed"
    # Engine outage must not silently complete/approve the process.
    assert repo.get_workflow_instance("proc-1") is None


def test_external_task_failure_calls_fail_endpoint_and_audits(deployment_context):
    repo, workspace, deployment = deployment_context
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    product = principal(
        "product-orders-deploy", ["product-deployers"], kind="service_principal"
    )
    service.deploy_bundled_definitions(approver)
    service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
    )
    task = service.list_tasks(approver)[0]
    service.complete_task(
        approver, task["taskId"], decision="approve", rationale="ok"
    )

    def failing_handler(job: dict) -> dict:
        raise RuntimeError("target adapter failed")

    results = service.process_external_tasks(
        worker_principal=product,
        executed_as=product,
        topic="deployment-apply",
        worker_id="deployer-worker-1",
        handler=failing_handler,
    )
    assert results[0]["status"] == "failed"
    assert any(
        entry["path"].endswith("/fail") for entry in fake.requests
    )
    assert not any(job["completed"] for job in fake.jobs.values())
    failed_event = [
        e for e in store.list_recent() if e["action"] == "workflow.external_task.failed"
    ][0]
    assert failed_event["outcome"] == "failed"
    assert "target adapter failed" in failed_event["metadata"]["error"]


def test_task_completion_records_deployment_approval_and_releases_job(
    deployment_context
):
    repo, workspace, deployment = deployment_context
    service, _fake, _store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    service.deploy_bundled_definitions(approver)
    job = repo.create_deployment_job(
        deployment["id"], workspace["id"], "apply", status="awaiting_approval"
    )
    service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="apply",
        rationale="rollout",
    )
    task = service.list_tasks(approver)[0]
    service.complete_task(
        approver, task["taskId"], decision="approve", rationale="reviewed"
    )
    approvals = repo.get_deployment_approvals(deployment["id"])
    assert len(approvals) == 1
    assert approvals[0]["decision"] == "approved"
    assert approvals[0]["approverSubject"] == "approver"
    assert approvals[0]["taskId"] == task["taskId"]
    assert approvals[0]["processDefinitionVersion"] == 1
    assert approvals[0]["rationale"] == "reviewed"
    assert repo.get_deployment_job(job["id"])["status"] == "queued"


def test_external_task_deployment_status_from_handler_is_preserved(
    deployment_context,
):
    repo, workspace, deployment = deployment_context
    service, fake, store = make_service(repo)
    approver = principal("approver", ["platform-approvers"])
    deployer = principal("deployer-user", ["product-deployers"])
    product = principal(
        "product-orders-deploy", ["product-deployers"], kind="service_principal"
    )
    service.deploy_bundled_definitions(approver)
    service.start_approval_workflow(
        deployer,
        deployment_id=deployment["id"],
        workspace_id=workspace["id"],
        requested_action="rollback",
        rationale="rollback rollout",
    )
    task = service.list_tasks(approver)[0]
    service.complete_task(
        approver, task["taskId"], decision="approve", rationale="rollback reviewed"
    )
    results = service.process_external_tasks(
        worker_principal=product,
        executed_as=product,
        topic="deployment-apply",
        worker_id="deployer-worker-1",
        handler=lambda job: {"applied": False, "deploymentStatus": "rolled_back"},
    )
    assert results[0]["status"] == "completed"
    assert repo.get_deployment(deployment["id"])["status"] == "rolled_back"
    event = [
        e
        for e in store.list_recent()
        if e["action"] == "workflow.external_task.completed"
    ][-1]
    assert event["metadata"]["deploymentStatus"] == "rolled_back"
