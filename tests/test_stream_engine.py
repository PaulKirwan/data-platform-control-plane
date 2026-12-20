from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx

from control_plane.delivery.deployer.adapters.stream import KafkaApicurioAdapter
from tests.stream_fake import FakeApicurioRegistry, FakeKafkaAdmin
from tests.support import valid_manifest, valid_stream_asset
from tests.test_deployment_engine import (
    create_deployment,
    create_job,
    iso,
    make_engine,
    worker_principal,
)


def seed_mixed_workspace(repo):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"].append(
        valid_stream_asset(workspace_id="production")
    )
    imported = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "b" * 40,
        },
    )
    workspace_id = imported["workspaceIds"][0]
    now = datetime.now(timezone.utc)
    for asset_id in imported["assetIds"]:
        repo.save_trust_snapshot(
            asset_id,
            {
                "observedAt": iso(now),
                "lastSuccessfulRun": iso(now - timedelta(minutes=1)),
                "qualityStatus": "passing",
                "healthStatus": "healthy",
                "runtimeUpstream": [],
            },
        )
    return imported, workspace_id


def make_stream_adapter():
    kafka = FakeKafkaAdmin()
    registry = FakeApicurioRegistry()
    adapter = KafkaApicurioAdapter(
        kafka_bootstrap_servers="kafka.test:9092",
        registry_url="http://registry.test",
        kafka_admin=kafka,
        transport=httpx.MockTransport(registry),
        timeout=1.0,
    )
    return adapter, kafka, registry


def test_mixed_database_and_stream_workspace_plans_applies_and_rolls_back(repo):
    _imported, workspace_id = seed_mixed_workspace(repo)
    stream_adapter, kafka, registry = make_stream_adapter()
    engine, fake_uc, broker, store, captured = make_engine(
        repo, stream_adapter=stream_adapter
    )
    worker = worker_principal()

    plan_deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, plan_deployment, workspace_id)
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "planned"
    plan = repo.get_deployment_plan(plan_deployment["id"])
    stream_step = next(
        step for step in plan["steps"] if step["assetId"] == "orders-stream"
    )
    assert stream_step["operation"] == "create"
    assert stream_step["afterState"]["topic"]["name"] == "orders-events"
    assert stream_step["afterState"]["schema"]["subject"] == "orders-events-value"
    assert kafka.topics == {}
    assert registry.artifacts == {}
    assert fake_uc.tables == {}

    apply_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, apply_deployment, workspace_id, approved_by="approver-user")
    applied = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert applied["status"] == "applied"
    assert set(fake_uc.tables) == {"unity.orders.raw_trips", "unity.orders.orders"}
    assert kafka.topics["orders-events"] == {
        "partitions": 6,
        "retentionMs": 604_800_000,
        "cleanupPolicy": "delete",
    }
    artifact = registry.artifacts["orders-events-value"]
    assert artifact["rules"] == {"COMPATIBILITY": "BACKWARD"}
    assert "owner:orders-team" in artifact["labels"]
    actions = repo.list_deployment_actions(apply_deployment["id"])
    assert {action["status"] for action in actions} == {"succeeded"}
    assert {action["executedAs"] for action in actions} == {
        "product-orders-runtime"
    }
    step_events = [
        event
        for event in store.list_recent()
        if event["action"] == "deployment.step.applied"
    ]
    stream_events = [
        event
        for event in step_events
        if event["metadata"].get("assetId") == "orders-stream"
    ]
    assert stream_events
    assert stream_events[-1]["executed_as"] == {
        "subject": "product-orders-runtime",
        "kind": "service_principal",
    }
    assert "kafka_apicurio" in json.dumps(captured)
    assert "token-product-orders-runtime" not in json.dumps(store.list_recent())
    assert "token-product-orders-runtime" not in json.dumps(captured)

    rollback_deployment = create_deployment(repo, workspace_id, "rollback")
    create_job(repo, rollback_deployment, workspace_id, approved_by="approver-user")
    rolled_back = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert rolled_back["status"] == "rolled_back"
    assert fake_uc.tables == {}
    assert kafka.topics == {}
    assert registry.artifacts == {}
    assert repo.get_deployment(apply_deployment["id"])["status"] == "rolled_back"


def test_mixed_workspace_second_apply_is_all_noop(repo):
    _imported, workspace_id = seed_mixed_workspace(repo)
    stream_adapter, kafka, registry = make_stream_adapter()
    engine, fake_uc, _broker, _store, _captured = make_engine(
        repo, stream_adapter=stream_adapter
    )
    worker = worker_principal()
    first_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, first_deployment, workspace_id, approved_by="approver-user")
    assert engine.run_next_job(worker_principal=worker, worker_id="worker-1")["status"] == "applied"
    writes = (fake_uc.writes, kafka.writes, registry.writes)
    second_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, second_deployment, workspace_id, approved_by="approver-user")
    second = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert second["status"] == "applied"
    assert (fake_uc.writes, kafka.writes, registry.writes) == writes
    second_plan = repo.get_deployment_plan(second_deployment["id"])
    assert {step["operation"] for step in second_plan["steps"]} == {"noop"}


def test_stream_adapter_outage_retries_job_and_never_applies(repo):
    _imported, workspace_id = seed_mixed_workspace(repo)
    stream_adapter, kafka, _registry = make_stream_adapter()
    kafka.down = True
    engine, fake_uc, _broker, _store, _captured = make_engine(
        repo, stream_adapter=stream_adapter
    )
    worker = worker_principal()
    deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, deployment, workspace_id)
    result = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert result["status"] == "retrying"
    assert result["errorCode"] == "adapter_unavailable"
    assert fake_uc.writes == 0
    kafka.down = False
    retried = engine.run_next_job(worker_principal=worker, worker_id="worker-2")
    assert retried["status"] == "planned"
