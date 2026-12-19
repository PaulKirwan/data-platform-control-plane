from __future__ import annotations

from datetime import datetime, timezone

import psycopg


def _seed_deployment(repo, name="deploy"):
    project = repo.create_project(
        {"name": name, "owner": "team", "projectProfile": "builder"}
    )
    workspace = repo.create_workspace(
        project["id"],
        {"name": "production", "environment": "production", "logicalIsolation": True},
    )
    deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "plan",
            "status": "queued",
            "initiator": "alice",
            "executedAs": "alice",
        },
    )
    return project, workspace, deployment


def test_deployment_jobs_lease_retry_release_and_failure(repo):
    _project, workspace, deployment = _seed_deployment(repo)
    job = repo.create_deployment_job(
        deployment["id"], workspace["id"], "plan", max_attempts=3
    )
    assert job["id"].startswith("job-")
    assert job["status"] == "queued"
    assert job["attempts"] == 0
    assert job["maxAttempts"] == 3

    claimed = repo.claim_next_deployment_job("worker-1", lease_seconds=60)
    assert claimed["id"] == job["id"]
    assert claimed["status"] == "leased"
    assert claimed["leaseOwner"] == "worker-1"
    assert claimed["attempts"] == 1
    assert claimed["leaseExpiresAt"] is not None
    # A second worker cannot claim a currently leased job.
    assert repo.claim_next_deployment_job("worker-2", lease_seconds=60) is None
    # A specific-deployment claim also respects the active lease.
    assert repo.claim_deployment_job(deployment["id"], "worker-2") is None

    updated = repo.update_deployment_job(
        job["id"],
        status="succeeded",
        result={"planHash": "abc"},
    )
    assert updated["status"] == "succeeded"
    assert updated["result"] == {"planHash": "abc"}
    assert updated["version"] == 3

    # Awaiting-approval jobs are not claimable until explicitly released.
    apply_deployment = repo.create_deployment(
        workspace["id"],
        {
            "action": "apply",
            "status": "queued",
            "initiator": "alice",
            "executedAs": "alice",
        },
    )
    awaiting = repo.create_deployment_job(
        apply_deployment["id"],
        workspace["id"],
        "apply",
        status="awaiting_approval",
    )
    assert repo.claim_deployment_job(apply_deployment["id"], "worker-1") is None
    released = repo.release_deployment_job(apply_deployment["id"])
    assert released["id"] == awaiting["id"]
    assert released["status"] == "queued"
    claimed_apply = repo.claim_deployment_job(apply_deployment["id"], "worker-1")
    assert claimed_apply["id"] == awaiting["id"]
    assert claimed_apply["status"] == "leased"

    failed = repo.fail_deployment_jobs(apply_deployment["id"], "approval rejected")
    assert failed[0]["status"] == "failed"
    assert failed[0]["error"] == "approval rejected"
    assert failed[0]["finishedAt"] is not None


def test_expired_lease_can_be_reclaimed_by_another_worker(repo, pg_url):
    _project, workspace, deployment = _seed_deployment(repo)
    job = repo.create_deployment_job(deployment["id"], workspace["id"], "plan")
    assert repo.claim_next_deployment_job("worker-1", lease_seconds=60)["id"] == job["id"]
    with psycopg.connect(pg_url) as conn:
        conn.execute(
            "UPDATE deployment_jobs SET lease_expires_at = now() - interval '1 minute' "
            "WHERE id = %s",
            (job["id"],),
        )
        conn.commit()
    reclaimed = repo.claim_next_deployment_job("worker-2", lease_seconds=60)
    assert reclaimed["id"] == job["id"]
    assert reclaimed["leaseOwner"] == "worker-2"
    assert reclaimed["attempts"] == 2


def test_deployment_plans_actions_approvals_and_latest_applied(repo):
    project, workspace, deployment = _seed_deployment(repo, "deploy2")
    plan = repo.save_deployment_plan(
        deployment["id"],
        workspace["id"],
        {
            "planHash": "p" * 64,
            "steps": [{"stepId": "step-01", "assetId": "orders-db", "operation": "create"}],
            "gateResult": {"allowed": True, "reasons": []},
            "summary": "create orders-db",
        },
    )
    assert plan["planHash"] == "p" * 64
    assert repo.get_deployment_plan(deployment["id"])["steps"][0]["assetId"] == "orders-db"
    assert repo.get_deployment_plan("missing") is None

    action = repo.record_deployment_action(
        {
            "deploymentId": deployment["id"],
            "stepId": "step-01",
            "assetId": "orders-db",
            "operation": "create",
            "status": "succeeded",
            "beforeState": None,
            "afterState": {"catalog": "unity"},
            "executedAs": "product-orders-deploy",
        }
    )
    assert action["id"].startswith("act-")
    actions = repo.list_deployment_actions(deployment["id"])
    assert len(actions) == 1
    assert actions[0]["afterState"] == {"catalog": "unity"}

    approval = repo.save_deployment_approval(
        {
            "deploymentId": deployment["id"],
            "taskId": "task-1",
            "approverSubject": "approver-user",
            "decision": "approved",
            "rationale": "reviewed",
            "processInstanceId": "proc-1",
            "processDefinitionKey": "deployment-approval",
            "processDefinitionVersion": 1,
        }
    )
    assert approval["id"].startswith("apr-")
    assert repo.get_deployment_approvals(deployment["id"])[0]["decision"] == "approved"

    principal = repo.get_service_principal("product-orders-runtime")
    assert principal is None  # manifest import creates principal rows; direct seed has none
    manifest_project = repo.apply_manifest(
        {
            "apiVersion": "control-plane.data-platform/v1alpha1",
            "kind": "Project",
            "metadata": {"name": "manifest-proj", "owner": "team"},
            "spec": {
                "projectProfile": "viewer",
                "servicePrincipals": [
                    {"name": "product-orders-runtime", "purpose": "runtime", "projectProfile": "runtime"}
                ],
                "workspaces": [
                    {
                        "name": "production",
                        "environment": "production",
                        "assets": [],
                    }
                ],
            },
        },
        {
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "a" * 40,
        },
    )
    principal = repo.get_service_principal("product-orders-runtime")
    assert principal["projectId"] == manifest_project["projectId"]
    assert principal["purpose"] == "runtime"

    # Mark the plan deployment applied and confirm latest-applied lookup.
    repo.update_deployment(deployment["id"], status="applied")
    latest = repo.latest_applied_deployment(workspace["id"])
    assert latest["id"] == deployment["id"]
    assert repo.latest_applied_deployment(workspace["id"], exclude_deployment_id=deployment["id"]) is None
