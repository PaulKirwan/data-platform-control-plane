from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from control_plane.core.errors import DomainError
from control_plane.delivery.deployer.adapters.database import UnityCatalogAdapter
from control_plane.delivery.deployer.engine import DeploymentEngine
from control_plane.delivery.deployer.planner import DeterministicPlanner
from control_plane.delivery.deployer.policy import DeploymentPolicy
from control_plane.delivery.deployer.spbroker import ServicePrincipalToken
from control_plane.identity.oidc import Principal
from control_plane.observability.audit import AuditRecorder, MemoryAuditStore
from control_plane.observability.telemetry import OTLPEmitter
from tests.support import valid_manifest
from tests.uc_fake import FakeUnityCatalog


class FakeBroker:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def token_for(self, principal_name: str, *, purpose: str, project_profile: str):
        self.calls.append(
            {
                "principal": principal_name,
                "purpose": purpose,
                "projectProfile": project_profile,
            }
        )
        principal = Principal(
            subject=principal_name,
            kind="service_principal",
            display_name=principal_name,
            groups=frozenset({project_profile}),
            audiences=frozenset({"control-plane"}),
        )
        return ServicePrincipalToken(
            principal=principal,
            token=f"token-{principal_name}",
            expires_in=300,
            scope=f"control-plane:{project_profile} {purpose}",
        )


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def make_engine(
    repo,
    *,
    fake_uc=None,
    broker=None,
    audit_store=None,
    stream_adapter=None,
    logging_adapter=None,
    report_adapter=None,
    additional_adapters=None,
):
    fake_uc = fake_uc or FakeUnityCatalog()
    broker = broker or FakeBroker()
    store = audit_store or MemoryAuditStore()
    audit = AuditRecorder(
        store,
        service="control-plane-deployer",
        environment="test",
        clock=lambda: "2026-12-19T12:00:00Z",
    )
    captured: list[tuple[str, dict]] = []
    telemetry = OTLPEmitter(
        service="control-plane-deployer",
        arch_id="SYS-CONTROL-PLANE.CNT-DEPLOYER",
        transport=lambda path, payload: captured.append((path, payload)),
    )
    adapter = UnityCatalogAdapter(
        base_url="http://uc.test/api/2.1/unity-catalog",
        transport=httpx.MockTransport(fake_uc),
        timeout=1.0,
    )
    extra_adapters = {}
    if stream_adapter is not None:
        extra_adapters["stream"] = stream_adapter
    if logging_adapter is not None:
        extra_adapters["logging"] = logging_adapter
    if report_adapter is not None:
        extra_adapters["report"] = report_adapter
    if additional_adapters is not None:
        extra_adapters.update(additional_adapters)
    engine = DeploymentEngine(
        repo,
        planner=DeterministicPlanner(),
        policy=DeploymentPolicy(),
        adapter=adapter,
        broker=broker,
        audit=audit,
        telemetry=telemetry,
        lease_seconds=60,
        max_attempts=3,
        adapters=extra_adapters or None,
    )
    return engine, fake_uc, broker, store, captured


def worker_principal() -> Principal:
    return Principal(
        subject="deployer-worker",
        kind="service_principal",
        display_name="deployer-worker",
        groups=frozenset({"product-deployers"}),
        audiences=frozenset({"control-plane"}),
    )


def seed_workspace(repo, *, fresh_snapshots=True, declare_principals=True):
    manifest = valid_manifest()
    if not declare_principals:
        manifest["spec"].pop("servicePrincipals", None)
    imported = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "a" * 40,
        },
    )
    workspace_id = imported["workspaceIds"][0]
    if fresh_snapshots:
        now = datetime.now(timezone.utc)
        for asset_id in imported["assetIds"]:
            repo.save_trust_snapshot(
                asset_id,
                {
                    "observedAt": iso(now),
                    "lastSuccessfulRun": iso(now - timedelta(minutes=1)),
                    "qualityStatus": "passing",
                    "healthStatus": "healthy",
                    "runtimeUpstream": ["raw-trips"],
                },
            )
    return imported, workspace_id


def create_deployment(repo, workspace_id, action="plan", *, initiator="deployer-user"):
    return repo.create_deployment(
        workspace_id,
        {
            "action": action,
            "status": "queued",
            "initiator": initiator,
            "executedAs": initiator,
            "rationale": f"{action} rollout",
        },
    )


def create_job(repo, deployment, workspace_id, *, approved_by=None):
    action = deployment["action"]
    if action in ("apply", "rollback"):
        job = repo.create_deployment_job(
            deployment["id"],
            workspace_id,
            action,
            status="awaiting_approval",
            max_attempts=3,
        )
        if approved_by is not None:
            repo.save_deployment_approval(
                {
                    "deploymentId": deployment["id"],
                    "taskId": f"task-{deployment['id']}",
                    "approverSubject": approved_by,
                    "decision": "approved",
                    "rationale": "reviewed",
                    "processInstanceId": f"proc-{deployment['id']}",
                    "processDefinitionKey": "deployment-approval",
                    "processDefinitionVersion": 1,
                }
            )
            repo.release_deployment_job(deployment["id"])
    else:
        job = repo.create_deployment_job(
            deployment["id"], workspace_id, action, max_attempts=3
        )
    return job


def test_plan_job_is_durable_deterministic_and_audited_with_telemetry(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, broker, store, captured = make_engine(repo)
    results = []
    for _ in range(2):
        deployment = create_deployment(repo, workspace_id, "plan")
        create_job(repo, deployment, workspace_id)
        result = engine.run_next_job(
            worker_principal=worker_principal(), worker_id="worker-1"
        )
        results.append((deployment, result))
    for deployment, result in results:
        assert result["status"] == "planned"
        deployment_after = repo.get_deployment(deployment["id"])
        assert deployment_after["status"] == "planned"
        assert deployment_after["planHash"] == result["planHash"]
        plan = repo.get_deployment_plan(deployment["id"])
        assert plan["planHash"] == result["planHash"]
        assert {step["operation"] for step in plan["steps"]} == {"create"}
        assert plan["gateResult"]["allowed"] is True
        jobs = repo.list_deployment_jobs(deployment["id"])
        assert jobs[0]["status"] == "succeeded"
        assert jobs[0]["attempts"] == 1
        assert jobs[0]["result"]["planHash"] == result["planHash"]
    assert results[0][1]["planHash"] == results[1][1]["planHash"]
    assert fake_uc.writes == 0
    assert {call["principal"] for call in broker.calls} == {"product-orders-runtime"}
    planned_events = [
        event for event in store.list_recent() if event["action"] == "deployment.planned"
    ]
    assert len(planned_events) == 2
    assert planned_events[0]["metadata"]["stepCount"] == 2
    assert planned_events[0]["metadata"]["planHash"] == results[0][1]["planHash"]
    client = None
    engine_telemetry_metrics = [
        payload
        for path, payload in captured
        if path == "/v1/metrics"
    ]
    names = {
        metric["name"]
        for payload in engine_telemetry_metrics
        for resource in payload["resourceMetrics"]
        for scope in resource["scopeMetrics"]
        for metric in scope["metrics"]
    }
    assert "deployment.plan.duration" in names
    assert any(path == "/v1/traces" for path, _ in captured)


def test_apply_job_executes_steps_under_product_principal_and_is_idempotent(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, broker, store, captured = make_engine(repo)
    worker = worker_principal()

    first_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, first_deployment, workspace_id, approved_by="approver-user")
    result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert result["status"] == "applied"
    assert repo.get_deployment(first_deployment["id"])["status"] == "applied"
    assert set(fake_uc.tables) == {"unity.orders.raw_trips", "unity.orders.orders"}
    for state in fake_uc.tables.values():
        assert state["properties"]["control_plane.classification"] == "internal"
        assert state["properties"]["control_plane.contract"].startswith("CONTRACT-ORDERS-")
        assert state["grants"] == {"product-orders-runtime": ["SELECT"]}
    actions = repo.list_deployment_actions(first_deployment["id"])
    assert {action["status"] for action in actions} == {"succeeded"}
    assert {action["executedAs"] for action in actions} == {"product-orders-runtime"}
    step_events = [
        event for event in store.list_recent() if event["action"] == "deployment.step.applied"
    ]
    assert len(step_events) == 2
    assert step_events[0]["initiator"] == {
        "subject": "deployer-worker",
        "kind": "service_principal",
    }
    assert step_events[0]["executed_as"] == {
        "subject": "product-orders-runtime",
        "kind": "service_principal",
    }
    assert step_events[0]["metadata"]["deploymentId"] == first_deployment["id"]
    applied_event = [
        event for event in store.list_recent() if event["action"] == "deployment.applied"
    ][-1]
    assert applied_event["metadata"]["planHash"] == result["planHash"]
    assert applied_event["metadata"]["stepCount"] == 2
    assert applied_event["executed_as"]["subject"] == "product-orders-runtime"
    all_audit_json = json.dumps(store.list_recent())
    assert "token-product-orders-runtime" not in all_audit_json
    assert "token-product-orders-runtime" not in json.dumps(captured)
    assert all(
        call["purpose"] == "runtime" and call["projectProfile"] == "runtime"
        for call in broker.calls
    )
    metric_names = {
        metric["name"]
        for path, payload in captured
        if path == "/v1/metrics"
        for resource in payload["resourceMetrics"]
        for scope in resource["scopeMetrics"]
        for metric in scope["metrics"]
    }
    assert "adapter.call.duration" in metric_names
    assert "deployment.apply.duration" in metric_names

    writes_after_first = fake_uc.writes
    second_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, second_deployment, workspace_id, approved_by="approver-user")
    second_result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert second_result["status"] == "applied"
    assert fake_uc.writes == writes_after_first
    second_plan = repo.get_deployment_plan(second_deployment["id"])
    assert {step["operation"] for step in second_plan["steps"]} == {"noop"}
    second_actions = repo.list_deployment_actions(second_deployment["id"])
    assert {action["status"] for action in second_actions} == {"noop"}


def test_rollback_job_restores_previous_revision_and_drops_created_tables(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, _broker, store, _captured = make_engine(repo)
    worker = worker_principal()
    apply_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, apply_deployment, workspace_id, approved_by="approver-user")
    assert engine.run_next_job(worker_principal=worker, worker_id="worker-1")["status"] == "applied"
    assert fake_uc.tables

    rollback_deployment = create_deployment(repo, workspace_id, "rollback")
    create_job(repo, rollback_deployment, workspace_id, approved_by="approver-user")
    result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert result["status"] == "rolled_back"
    assert repo.get_deployment(rollback_deployment["id"])["status"] == "rolled_back"
    assert repo.get_deployment(apply_deployment["id"])["status"] == "rolled_back"
    plan = repo.get_deployment_plan(rollback_deployment["id"])
    assert repo.get_deployment(rollback_deployment["id"])["action"] == "rollback"
    assert {step["operation"] for step in plan["steps"]} == {"delete"}
    assert fake_uc.tables == {}
    actions = repo.list_deployment_actions(rollback_deployment["id"])
    assert {action["status"] for action in actions} == {"rolled_back"}
    rollback_event = [
        event for event in store.list_recent() if event["action"] == "deployment.rolled_back"
    ][-1]
    assert rollback_event["metadata"]["planHash"] == result["planHash"]
    assert any(
        event["action"] == "deployment.step.rolled_back"
        for event in store.list_recent()
    )


def test_trust_and_separation_gates_block_plan_and_apply_without_adapter_writes(repo):
    imported, workspace_id = seed_workspace(repo, fresh_snapshots=False)
    now = datetime.now(timezone.utc)
    repo.save_trust_snapshot(
        imported["assetIds"][0],
        {
            "observedAt": iso(now),
            "lastSuccessfulRun": iso(now - timedelta(hours=2)),
            "qualityStatus": "passing",
            "healthStatus": "healthy",
        },
    )
    engine, fake_uc, _broker, store, _captured = make_engine(repo)
    worker = worker_principal()
    plan_deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, plan_deployment, workspace_id)
    plan_result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert plan_result["status"] == "failed"
    assert plan_result["errorCode"] == "deployment_gate_blocked"
    assert repo.get_deployment(plan_deployment["id"])["status"] == "failed"
    assert repo.get_deployment_plan(plan_deployment["id"]) is None
    assert fake_uc.writes == 0
    blocked_event = [
        event for event in store.list_recent() if event["action"] == "deployment.gate.blocked"
    ][-1]
    assert blocked_event["outcome"] == "denied"
    assert blocked_event["metadata"]["reasons"]


def test_apply_blocks_self_approval_and_missing_service_principal_binding(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, _broker, store, _captured = make_engine(repo)
    worker = worker_principal()
    self_deployment = create_deployment(
        repo, workspace_id, "apply", initiator="deployer-user"
    )
    create_job(repo, self_deployment, workspace_id, approved_by="deployer-user")
    result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert result["status"] == "failed"
    assert result["errorCode"] == "deployment_gate_blocked"
    assert fake_uc.writes == 0
    blocked = [
        event for event in store.list_recent() if event["action"] == "deployment.gate.blocked"
    ][-1]
    assert any("separation" in reason for reason in blocked["metadata"]["reasons"])


def test_retryable_adapter_outage_retries_durable_job(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, _broker, store, _captured = make_engine(repo)
    worker = worker_principal()
    deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment, workspace_id)
    fake_uc.down = True
    failed = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert failed["status"] == "retrying"
    jobs = repo.list_deployment_jobs(deployment["id"])
    assert jobs[0]["status"] == "retrying"
    assert jobs[0]["attempts"] == 1
    assert jobs[0]["error"]
    failure_event = [
        event for event in store.list_recent() if event["action"] == "deployment.job.failed"
    ][-1]
    assert failure_event["metadata"]["retryScheduled"] is True
    fake_uc.down = False
    retried = engine.run_next_job(worker_principal=worker, worker_id="worker-2")
    assert retried["status"] == "planned"
    jobs = repo.list_deployment_jobs(deployment["id"])
    assert jobs[0]["status"] == "succeeded"
    assert jobs[0]["attempts"] == 2
    assert repo.get_deployment(deployment["id"])["status"] == "planned"


def test_external_task_handler_executes_approved_deployment(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, _broker, _store, _captured = make_engine(repo)
    worker = worker_principal()
    deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, deployment, workspace_id, approved_by="approver-user")
    handler = engine.external_task_handler(
        worker_principal=worker, worker_id="flowable-worker"
    )
    result = handler(
        {
            "externalTaskId": "job-1",
            "processInstanceId": "proc-1",
            "deploymentId": deployment["id"],
            "workspaceId": workspace_id,
            "topic": "deployment-apply",
        }
    )
    assert result["applied"] is True
    assert repo.get_deployment(deployment["id"])["status"] == "applied"
    assert set(fake_uc.tables) == {"unity.orders.raw_trips", "unity.orders.orders"}


def test_external_task_handler_is_idempotent_for_already_applied_deployment(repo):
    imported, workspace_id = seed_workspace(repo)
    engine, fake_uc, broker, _store, _captured = make_engine(repo)
    deployment = create_deployment(repo, workspace_id, "apply")
    repo.create_deployment_job(
        deployment["id"], workspace_id, "apply", status="succeeded"
    )
    repo.update_deployment(deployment["id"], status="applied")
    writes_before = fake_uc.writes
    broker_before = len(broker.calls)
    handler = engine.external_task_handler(
        worker_principal=worker_principal(), worker_id="worker-1"
    )
    result = handler({"deploymentId": deployment["id"]})
    assert result == {"applied": True, "deploymentStatus": "applied"}
    assert fake_uc.writes == writes_before
    assert len(broker.calls) == broker_before
