from __future__ import annotations

from datetime import datetime, timedelta, timezone

from control_plane.core.errors import ServiceUnavailableError
from control_plane.delivery.deployer.engine import DeploymentEngine
from control_plane.identity.oidc import Principal
from tests.test_deployment_engine import (
    create_deployment,
    make_engine,
    seed_workspace,
    worker_principal,
)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class FakeApprovalWorkflow:
    """Records the engine's plan-bound approval start and updates local state."""

    def __init__(self, repo) -> None:
        self.repo = repo
        self.calls: list[dict] = []
        self.down = False
        self.sequence = 0

    def start_approval_workflow(
        self,
        principal: Principal,
        *,
        deployment_id: str,
        workspace_id: str,
        requested_action: str,
        rationale=None,
        executed_as: Principal | None = None,
        correlation_id=None,
        plan_hash=None,
        plan_summary=None,
        gate_result=None,
    ) -> dict:
        self.calls.append(
            {
                "principal": principal,
                "executed_as": executed_as,
                "deployment_id": deployment_id,
                "workspace_id": workspace_id,
                "requested_action": requested_action,
                "rationale": rationale,
                "plan_hash": plan_hash,
                "plan_summary": plan_summary,
                "gate_result": gate_result,
                "correlation_id": correlation_id,
            }
        )
        if self.down:
            raise ServiceUnavailableError(
                "workflow engine unavailable", code="workflow_unavailable"
            )
        self.sequence += 1
        process_id = f"proc-plan-{self.sequence}"
        gate = dict(gate_result or {})
        self.repo.save_workflow_instance(
            {
                "processInstanceId": process_id,
                "processDefinitionKey": "deployment-approval",
                "processDefinitionVersion": 1,
                "deploymentId": deployment_id,
                "workspaceId": workspace_id,
                "businessKey": deployment_id,
                "status": "running",
                "metadata": {
                    "requestedAction": requested_action,
                    "initiator": principal.subject,
                    "executedAs": (executed_as or principal).subject,
                    "planHash": plan_hash,
                    "planSummary": plan_summary,
                    "gateAllowed": gate.get("allowed"),
                    "gateReasons": list(gate.get("reasons") or []),
                    "gateWarnings": list(gate.get("warnings") or []),
                },
            }
        )
        deployment = self.repo.update_deployment(
            deployment_id,
            status="awaiting_approval",
            processInstanceId=process_id,
        )
        return {
            "deployment": deployment,
            "processInstanceId": process_id,
            "processDefinitionKey": "deployment-approval",
            "processDefinitionVersion": 1,
        }


def make_engine_with_workflow(repo, workflow):
    engine, fake_uc, broker, store, captured = make_engine(repo)
    engine.workflow_service = workflow
    return engine, fake_uc, broker, store, captured


def approve_deployment(repo, deployment_id: str, *, plan_hash: str, approver="approver-user"):
    repo.save_deployment_approval(
        {
            "deploymentId": deployment_id,
            "taskId": f"task-{deployment_id}",
            "approverSubject": approver,
            "decision": "approved",
            "rationale": "plan reviewed",
            "processInstanceId": f"proc-{deployment_id}",
            "processDefinitionKey": "deployment-approval",
            "processDefinitionVersion": 1,
            "planHash": plan_hash,
        }
    )
    repo.release_deployment_job(deployment_id)


def test_apply_job_plans_first_starts_bound_approval_then_applies(repo):
    imported, workspace_id = seed_workspace(repo)
    workflow = FakeApprovalWorkflow(repo)
    engine, fake_uc, broker, store, _captured = make_engine_with_workflow(
        repo, workflow
    )
    worker = worker_principal()
    deployment = create_deployment(repo, workspace_id, "apply")
    repo.create_deployment_job(
        deployment["id"], workspace_id, "apply", status="queued", max_attempts=3
    )

    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "awaiting_approval"
    assert planned["planHash"]
    assert len(workflow.calls) == 1
    call = workflow.calls[0]
    assert call["deployment_id"] == deployment["id"]
    assert call["requested_action"] == "apply"
    assert call["plan_hash"] == planned["planHash"]
    assert call["plan_summary"] == planned["summary"]
    assert call["gate_result"]["allowed"] is True
    assert call["principal"].subject == "deployer-user"
    assert call["executed_as"].subject == "deployer-user"
    assert fake_uc.writes == 0
    assert broker.calls  # planning observes under the product principal

    saved_plan = repo.get_deployment_plan(deployment["id"])
    assert saved_plan["planHash"] == planned["planHash"]
    assert saved_plan["gateResult"]["allowed"] is True
    after_plan = repo.get_deployment(deployment["id"])
    assert after_plan["status"] == "awaiting_approval"
    assert after_plan["planHash"] == planned["planHash"]
    assert after_plan["processInstanceId"] == planned["processInstanceId"]
    job = repo.list_deployment_jobs(deployment["id"])[0]
    assert job["status"] == "awaiting_approval"
    assert job["result"]["planHash"] == planned["planHash"]
    assert any(
        event["action"] == "deployment.plan.awaiting_approval"
        for event in store.list_recent()
    )

    approve_deployment(repo, deployment["id"], plan_hash=planned["planHash"])
    applied = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert applied["status"] == "applied"
    assert applied["planHash"] == planned["planHash"]
    assert fake_uc.writes > 0
    applied_deployment = repo.get_deployment(deployment["id"])
    assert applied_deployment["status"] == "applied"
    assert applied_deployment["executedAs"] == "product-orders-runtime"
    assert applied_deployment["executedAsKind"] == "service_principal"


def test_changed_state_after_approval_fails_closed_with_plan_changed(repo):
    imported, workspace_id = seed_workspace(repo)
    workflow = FakeApprovalWorkflow(repo)
    engine, fake_uc, _broker, store, _captured = make_engine_with_workflow(
        repo, workflow
    )
    worker = worker_principal()
    deployment = create_deployment(repo, workspace_id, "apply")
    repo.create_deployment_job(
        deployment["id"], workspace_id, "apply", status="queued", max_attempts=3
    )
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "awaiting_approval"

    asset = repo.get_asset(imported["assetIds"][0])
    changed = {**asset, "owner": "changed-team"}
    repo.update_asset(asset["id"], changed, expected_version=asset["version"])
    approve_deployment(repo, deployment["id"], plan_hash=planned["planHash"])
    result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert result["status"] == "failed"
    assert result["errorCode"] == "plan_changed"
    assert fake_uc.writes == 0
    deployment_after = repo.get_deployment(deployment["id"])
    assert deployment_after["status"] == "failed"
    assert "plan" in (deployment_after.get("summary") or "").lower()
    changed_event = [
        event for event in store.list_recent() if event["action"] == "deployment.plan.changed"
    ]
    assert changed_event and changed_event[-1]["outcome"] == "denied"
    assert changed_event[-1]["metadata"]["approvedPlanHash"] == planned["planHash"]
    assert changed_event[-1]["metadata"]["currentPlanHash"] != planned["planHash"]


def test_mismatched_approval_plan_hash_is_blocked_without_adapter_writes(repo):
    imported, workspace_id = seed_workspace(repo)
    workflow = FakeApprovalWorkflow(repo)
    engine, fake_uc, _broker, store, _captured = make_engine_with_workflow(
        repo, workflow
    )
    worker = worker_principal()
    deployment = create_deployment(repo, workspace_id, "apply")
    repo.create_deployment_job(
        deployment["id"], workspace_id, "apply", status="queued", max_attempts=3
    )
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "awaiting_approval"
    approve_deployment(repo, deployment["id"], plan_hash="f" * 64)
    result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert result["status"] == "failed"
    assert result["errorCode"] == "deployment_gate_blocked"
    assert fake_uc.writes == 0
    blocked = [
        event for event in store.list_recent() if event["action"] == "deployment.gate.blocked"
    ][-1]
    reasons = " ".join(blocked["metadata"]["reasons"]).lower()
    assert "plan" in reasons or "approval" in reasons
