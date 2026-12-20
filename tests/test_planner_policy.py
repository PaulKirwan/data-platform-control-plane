from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from control_plane.core.errors import ValidationError
from control_plane.delivery.deployer.planner import (
    DeterministicPlanner,
    build_rollback_steps,
    desired_database_state,
    order_assets,
)
from control_plane.delivery.deployer.policy import DeploymentPolicy
from tests.support import valid_asset


def asset(asset_id, *, links=None, owner="orders-team", config=None):
    data = valid_asset(
        asset_id=asset_id,
        workspace_id="ws-prod",
        owner=owner,
        links=links or [],
    )
    if config is not None:
        data["configuration"] = config
    return data


def test_desired_state_includes_governance_metadata_and_product_grant():
    state = desired_database_state(asset("orders-db"))
    assert state["catalog"] == "unity"
    assert state["schema"] == "orders"
    assert state["table"] == "orders"
    assert state["owner"] == "orders-team"
    assert state["properties"]["control_plane.owner"] == "orders-team"
    assert state["properties"]["control_plane.classification"] == "internal"
    assert state["properties"]["control_plane.contract"] == "CONTRACT-ORDERS-DB"
    assert state["properties"]["control_plane.schema_version"] == "1.0.0"
    assert state["properties"]["control_plane.service_principal"] == "product-orders-runtime"
    assert state["properties"]["control_plane.format"] == "iceberg"
    assert state["grants"] == {"product-orders-runtime": ["SELECT"]}


def test_order_assets_is_deterministic_and_respects_links():
    raw = asset("raw-trips")
    orders = asset(
        "orders-db",
        links=[{"role": "source", "targetAssetId": "raw-trips"}],
    )
    report = asset(
        "orders-report",
        links=[{"role": "source", "targetAssetId": "orders-db"}],
    )
    ordered = order_assets([report, orders, raw])
    assert [item["id"] for item in ordered] == [
        "raw-trips",
        "orders-db",
        "orders-report",
    ]

    cycle_a = asset(
        "cycle-a",
        links=[{"role": "source", "targetAssetId": "cycle-b"}],
    )
    cycle_b = asset(
        "cycle-b",
        links=[{"role": "source", "targetAssetId": "cycle-a"}],
    )
    with pytest.raises(ValidationError):
        order_assets([cycle_a, cycle_b])


def test_planner_creates_update_noop_steps_with_deterministic_hash():
    planner = DeterministicPlanner()
    orders = asset("orders-db")
    raw = asset(
        "raw-trips",
        config={"catalog": "unity", "schema": "orders", "table": "raw_trips"},
    )
    desired_orders = desired_database_state(orders)
    desired_raw = desired_database_state(raw)
    plan_one = planner.build_plan(
        workspace_id="ws-prod",
        assets=[orders, raw],
        observations={"orders-db": desired_orders},
        action="apply",
    )
    plan_two = planner.build_plan(
        workspace_id="ws-prod",
        assets=[raw, orders],
        observations={"raw-trips": None, "orders-db": desired_orders},
        action="apply",
    )
    assert plan_one["planHash"] == plan_two["planHash"]
    operations = {step["assetId"]: step["operation"] for step in plan_one["steps"]}
    assert operations == {"raw-trips": "create", "orders-db": "noop"}
    assert [step["assetId"] for step in plan_one["steps"]] == [
        "orders-db",
        "raw-trips",
    ]
    assert "create" in plan_one["summary"] and "noop" in plan_one["summary"]

    changed_orders = asset("orders-db", owner="new-team")
    plan_three = planner.build_plan(
        workspace_id="ws-prod",
        assets=[orders, raw],
        observations={
            "orders-db": desired_orders,
            "raw-trips": desired_raw,
        },
        action="apply",
    )
    assert plan_three["planHash"] != plan_one["planHash"]
    changed_plan = planner.build_plan(
        workspace_id="ws-prod",
        assets=[changed_orders, raw],
        observations={
            "orders-db": desired_orders,
            "raw-trips": desired_raw,
        },
        action="apply",
    )
    changed_ops = {step["assetId"]: step["operation"] for step in changed_plan["steps"]}
    assert changed_ops["orders-db"] == "update"
    assert changed_plan["planHash"] != plan_three["planHash"]


def test_planner_rejects_unsupported_asset_kind_and_supports_mixed_stream_plan():
    planner = DeterministicPlanner()
    pipeline = asset(
        "orders-pipeline",
        config={"orchestrator": "dagster", "job": "orders"},
    )
    pipeline["kind"] = "pipeline"
    with pytest.raises(ValidationError):
        planner.build_plan(
            workspace_id="ws-prod",
            assets=[pipeline],
            observations={},
            action="plan",
        )
    stream = asset(
        "orders-stream",
        config={
            "topic": "orders-events",
            "retention": "7 days",
            "partitions": 3,
        },
    )
    stream["kind"] = "stream"
    stream["name"] = "Orders Stream"
    stream["contract"] = "CONTRACT-ORDERS-STREAM"
    mixed = planner.build_plan(
        workspace_id="ws-prod",
        assets=[stream, asset("orders-db")],
        observations={},
        action="plan",
    )
    assert {step["assetId"] for step in mixed["steps"]} == {
        "orders-db",
        "orders-stream",
    }
    stream_step = next(
        step for step in mixed["steps"] if step["assetId"] == "orders-stream"
    )
    assert stream_step["afterState"]["topic"]["name"] == "orders-events"
    assert stream_step["afterState"]["schema"]["subject"] == "orders-events-value"


def test_rollback_steps_reverse_successful_actions():
    actions = [
        {
            "stepId": "step-00-raw-trips",
            "assetId": "raw-trips",
            "operation": "create",
            "status": "succeeded",
            "beforeState": None,
            "afterState": desired_database_state(asset("raw-trips")),
        },
        {
            "stepId": "step-01-orders-db",
            "assetId": "orders-db",
            "operation": "update",
            "status": "succeeded",
            "beforeState": {
                "catalog": "unity",
                "schema": "orders",
                "table": "orders",
                "owner": "old-team",
            },
            "afterState": desired_database_state(asset("orders-db")),
        },
        {
            "stepId": "step-02-noop",
            "assetId": "noop-db",
            "operation": "create",
            "status": "noop",
            "beforeState": None,
            "afterState": {},
        },
    ]
    steps = build_rollback_steps(actions)
    assert [step["assetId"] for step in steps] == ["orders-db", "raw-trips"]
    assert steps[0]["operation"] == "rollback"
    assert steps[0]["afterState"]["owner"] == "old-team"
    assert steps[1]["operation"] == "delete"
    assert steps[1]["afterState"] is None


def test_deployment_policy_blocks_trust_failures_and_unapproved_or_self_approved():
    now = datetime.now(timezone.utc)
    policy = DeploymentPolicy()
    orders = asset("orders-db")
    good_snapshot = {
        "observedAt": now.isoformat().replace("+00:00", "Z"),
        "lastSuccessfulRun": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "qualityStatus": "passing",
        "healthStatus": "healthy",
    }
    deployment = {
        "id": "dep-1",
        "initiator": "deployer-user",
        "action": "apply",
        "workspaceId": "ws-prod",
    }
    allowed = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[],
        action="plan",
        now=now,
    )
    assert allowed["allowed"] is True
    assert allowed["trustGates"]["orders-db"]["allowed"] is True

    stale = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={
            "orders-db": {
                **good_snapshot,
                "lastSuccessfulRun": (now - timedelta(hours=2))
                .isoformat()
                .replace("+00:00", "Z"),
            }
        },
        approvals=[],
        action="plan",
        now=now,
    )
    assert stale["allowed"] is False
    assert any("orders-db" in reason for reason in stale["reasons"])

    apply_without_approval = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[],
        action="apply",
        now=now,
    )
    assert apply_without_approval["allowed"] is False
    assert any("approval" in reason for reason in apply_without_approval["reasons"])

    self_approved = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[
            {
                "decision": "approved",
                "approverSubject": "deployer-user",
                "taskId": "task-1",
            }
        ],
        action="apply",
        now=now,
    )
    assert self_approved["allowed"] is False
    assert any("separation" in reason for reason in self_approved["reasons"])

    approved = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[
            {
                "decision": "approved",
                "approverSubject": "approver-user",
                "taskId": "task-1",
            }
        ],
        action="apply",
        now=now,
    )
    assert approved["allowed"] is True

    rollback_stale = policy.evaluate(
        deployment={**deployment, "action": "rollback"},
        assets=[orders],
        snapshots={},
        approvals=[
            {
                "decision": "approved",
                "approverSubject": "approver-user",
                "taskId": "task-1",
            }
        ],
        action="rollback",
        now=now,
    )
    assert rollback_stale["allowed"] is True


def test_deployment_policy_binds_approval_to_plan_hash_and_supports_plan_phase():
    now = datetime.now(timezone.utc)
    policy = DeploymentPolicy()
    orders = asset("orders-db")
    good_snapshot = {
        "observedAt": now.isoformat().replace("+00:00", "Z"),
        "lastSuccessfulRun": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "qualityStatus": "passing",
        "healthStatus": "healthy",
    }
    deployment = {
        "id": "dep-1",
        "initiator": "deployer-user",
        "action": "apply",
        "workspaceId": "ws-prod",
    }
    pre_approval = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[],
        action="apply",
        now=now,
        require_approval=False,
    )
    assert pre_approval["allowed"] is True
    mismatched = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[
            {
                "decision": "approved",
                "approverSubject": "approver-user",
                "taskId": "task-1",
                "planHash": "f" * 64,
            }
        ],
        action="apply",
        now=now,
        plan_hash="a" * 64,
    )
    assert mismatched["allowed"] is False
    assert any("plan" in reason.lower() for reason in mismatched["reasons"])
    matched = policy.evaluate(
        deployment=deployment,
        assets=[orders],
        snapshots={"orders-db": good_snapshot},
        approvals=[
            {
                "decision": "approved",
                "approverSubject": "approver-user",
                "taskId": "task-1",
                "planHash": "a" * 64,
            }
        ],
        action="apply",
        now=now,
        plan_hash="a" * 64,
    )
    assert matched["allowed"] is True
