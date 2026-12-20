from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx

from control_plane.delivery.deployer.adapters.logging import LoggingGrafanaAdapter
from tests.logging_fake import FakeGrafana
from tests.stream_fake import FakeKafkaAdmin
from tests.support import valid_logging_asset, valid_manifest
from tests.test_deployment_engine import (
    create_deployment,
    create_job,
    iso,
    make_engine,
    worker_principal,
)


def seed_logging_workspace(repo):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"] = [
        valid_logging_asset(workspace_id="production")
    ]
    imported = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "c" * 40,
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


def make_logging_adapter():
    kafka = FakeKafkaAdmin()
    kafka.topics["telemetry.live.audit"] = {
        "partitions": 1,
        "retentionMs": 604_800_000,
        "cleanupPolicy": "delete",
    }
    grafana = FakeGrafana()
    adapter = LoggingGrafanaAdapter(
        kafka_bootstrap_servers="kafka.test:9092",
        grafana_url="http://grafana.test",
        kafka_admin=kafka,
        username="admin",
        password="secret-grafana-password",
        transport=httpx.MockTransport(grafana),
        timeout=1.0,
    )
    return adapter, kafka, grafana


def test_logging_workspace_plans_applies_and_rolls_back(repo):
    _imported, workspace_id = seed_logging_workspace(repo)
    logging_adapter, kafka, grafana = make_logging_adapter()
    engine, fake_uc, _broker, store, captured = make_engine(
        repo, logging_adapter=logging_adapter
    )
    worker = worker_principal()

    plan_deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, plan_deployment, workspace_id)
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "planned"
    plan = repo.get_deployment_plan(plan_deployment["id"])
    step = plan["steps"][0]
    assert step["assetId"] == "orders-logging"
    assert step["operation"] == "update"
    assert step["afterState"]["topic"]["name"] == "telemetry.live.audit"
    assert step["afterState"]["topic"]["retentionMs"] == 30 * 86_400_000
    assert step["afterState"]["dashboard"]["folderTitle"] == "Platform"
    assert kafka.topics["telemetry.live.audit"]["retentionMs"] == 604_800_000
    assert grafana.dashboards == {}
    assert fake_uc.tables == {}

    apply_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, apply_deployment, workspace_id, approved_by="approver-user")
    applied = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert applied["status"] == "applied"
    assert kafka.topics["telemetry.live.audit"]["retentionMs"] == 30 * 86_400_000
    assert len(grafana.dashboards) == 1
    dashboard = next(iter(grafana.dashboards.values()))
    assert dashboard["title"] == "Orders Logging - platform.audit"
    actions = repo.list_deployment_actions(apply_deployment["id"])
    assert {action["status"] for action in actions} == {"succeeded"}
    assert {action["executedAs"] for action in actions} == {
        "product-orders-runtime"
    }
    assert "grafana_logging" in json.dumps(captured)
    assert "secret-grafana-password" not in json.dumps(store.list_recent())
    assert "secret-grafana-password" not in json.dumps(captured)

    rollback_deployment = create_deployment(repo, workspace_id, "rollback")
    create_job(repo, rollback_deployment, workspace_id, approved_by="approver-user")
    rolled_back = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert rolled_back["status"] == "rolled_back"
    assert kafka.topics["telemetry.live.audit"]["retentionMs"] == 604_800_000
    assert grafana.dashboards == {}
    assert repo.get_deployment(apply_deployment["id"])["status"] == "rolled_back"


def test_logging_workspace_second_apply_is_noop(repo):
    _imported, workspace_id = seed_logging_workspace(repo)
    logging_adapter, kafka, grafana = make_logging_adapter()
    engine, _fake_uc, _broker, _store, _captured = make_engine(
        repo, logging_adapter=logging_adapter
    )
    worker = worker_principal()
    first_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, first_deployment, workspace_id, approved_by="approver-user")
    assert engine.run_next_job(worker_principal=worker, worker_id="worker-1")["status"] == "applied"
    writes = (kafka.writes, grafana.writes)
    second_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, second_deployment, workspace_id, approved_by="approver-user")
    second = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert second["status"] == "applied"
    assert (kafka.writes, grafana.writes) == writes
    assert {
        step["operation"]
        for step in repo.get_deployment_plan(second_deployment["id"])["steps"]
    } == {"noop"}
