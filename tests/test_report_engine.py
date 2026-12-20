from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx

from control_plane.delivery.deployer.adapters.report import ReportBiAdapter
from tests.logging_fake import FakeGrafana
from tests.report_fake import FakeMetabase
from tests.support import valid_manifest, valid_report_asset
from tests.test_deployment_engine import (
    create_deployment,
    create_job,
    iso,
    make_engine,
    worker_principal,
)


def seed_report_workspace(repo):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"] = [
        valid_report_asset(asset_id="orders-dashboard-report"),
        valid_report_asset(
            asset_id="orders-question-report",
            name="Orders Question Report",
            configuration={
                "semanticModel": "trips",
                "refreshSchedule": "0 * * * *",
                "format": "question",
                "audience": "analyst",
                "query": "SELECT MEASURE(trips.count) AS trips FROM trips",
            },
        ),
    ]
    imported = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "d" * 40,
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


def make_report_adapter():
    grafana = FakeGrafana()
    metabase = FakeMetabase()
    adapter = ReportBiAdapter(
        grafana_url="http://grafana.test",
        metabase_url="http://metabase.test",
        grafana_username="admin",
        grafana_password="secret-grafana-password",
        metabase_username="admin@data-platform.local",
        metabase_password="secret-metabase-password",
        grafana_transport=httpx.MockTransport(grafana),
        metabase_transport=httpx.MockTransport(metabase),
        timeout=1.0,
    )
    return adapter, grafana, metabase


def test_report_workspace_plans_applies_and_rolls_back_dashboard_and_question(repo):
    _imported, workspace_id = seed_report_workspace(repo)
    report_adapter, grafana, metabase = make_report_adapter()
    engine, fake_uc, _broker, store, captured = make_engine(
        repo, report_adapter=report_adapter
    )
    worker = worker_principal()

    plan_deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, plan_deployment, workspace_id)
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "planned"
    plan = repo.get_deployment_plan(plan_deployment["id"])
    steps = {step["assetId"]: step for step in plan["steps"]}
    assert steps["orders-dashboard-report"]["operation"] == "create"
    assert steps["orders-dashboard-report"]["afterState"]["resource"] == (
        "grafana_dashboard"
    )
    assert steps["orders-question-report"]["operation"] == "create"
    assert steps["orders-question-report"]["afterState"]["resource"] == (
        "metabase_card"
    )
    assert grafana.dashboards == {}
    assert metabase.cards == {}
    assert fake_uc.tables == {}

    apply_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, apply_deployment, workspace_id, approved_by="approver-user")
    applied = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert applied["status"] == "applied"
    assert len(grafana.dashboards) == 1
    assert len(metabase.cards) == 1
    actions = repo.list_deployment_actions(apply_deployment["id"])
    assert {action["status"] for action in actions} == {"succeeded"}
    assert {action["executedAs"] for action in actions} == {
        "product-orders-runtime"
    }
    assert "grafana_metabase" in json.dumps(captured)
    assert "secret-grafana-password" not in json.dumps(store.list_recent())
    assert "secret-metabase-password" not in json.dumps(store.list_recent())
    assert "secret-grafana-password" not in json.dumps(captured)
    assert "secret-metabase-password" not in json.dumps(captured)

    rollback_deployment = create_deployment(repo, workspace_id, "rollback")
    create_job(repo, rollback_deployment, workspace_id, approved_by="approver-user")
    rolled_back = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert rolled_back["status"] == "rolled_back"
    assert grafana.dashboards == {}
    assert metabase.cards == {}
    assert repo.get_deployment(apply_deployment["id"])["status"] == "rolled_back"


def test_report_workspace_second_apply_is_noop(repo):
    _imported, workspace_id = seed_report_workspace(repo)
    report_adapter, grafana, metabase = make_report_adapter()
    engine, _fake_uc, _broker, _store, _captured = make_engine(
        repo, report_adapter=report_adapter
    )
    worker = worker_principal()
    first_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, first_deployment, workspace_id, approved_by="approver-user")
    assert engine.run_next_job(worker_principal=worker, worker_id="worker-1")["status"] == "applied"
    writes = (grafana.writes, metabase.writes)
    second_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, second_deployment, workspace_id, approved_by="approver-user")
    second = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert second["status"] == "applied"
    assert (grafana.writes, metabase.writes) == writes
    assert {
        step["operation"]
        for step in repo.get_deployment_plan(second_deployment["id"])["steps"]
    } == {"noop"}
