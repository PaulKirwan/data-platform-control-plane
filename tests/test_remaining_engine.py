from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx

from control_plane.delivery.deployer.adapters.agent_tool import AgentToolAdapter
from control_plane.delivery.deployer.adapters.component import ComponentAdapter
from control_plane.delivery.deployer.adapters.pipeline import PipelineAdapter
from control_plane.delivery.deployer.adapters.web import WebInterfaceAdapter
from tests.dagster_fake import FakeDagster
from tests.portainer_fake import FakePortainer
from tests.supabase_fake import FakeSupabaseStorage
from tests.support import (
    valid_agent_tool_asset,
    valid_component_asset,
    valid_manifest,
    valid_pipeline_asset,
    valid_web_interface_asset,
)
from tests.test_deployment_engine import (
    create_deployment,
    create_job,
    iso,
    make_engine,
    worker_principal,
)


def make_remaining_adapters():
    storage = FakeSupabaseStorage()
    dagster = FakeDagster(["reconcile_job", "daily_platform"])
    portainer = FakePortainer(images={"alpine:3.20", "data-platform/apps:latest"})
    web = WebInterfaceAdapter(
        supabase_url="http://supabase.test",
        service_role_key="test-service-key",
        anon_key="test-anon-key",
        transport=httpx.MockTransport(storage),
        timeout=1.0,
    )
    pipeline = PipelineAdapter(
        supabase_url="http://supabase.test",
        service_role_key="test-service-key",
        anon_key="test-anon-key",
        dagster_graphql_url="http://dagster.test/graphql",
        supabase_transport=httpx.MockTransport(storage),
        dagster_transport=httpx.MockTransport(dagster),
        timeout=1.0,
    )
    component = ComponentAdapter(
        portainer_url="http://portainer.test",
        username="admin",
        password="secret-portainer-password",
        transport=httpx.MockTransport(portainer),
        timeout=1.0,
    )
    agent_tool = AgentToolAdapter(
        supabase_url="http://supabase.test",
        service_role_key="test-service-key",
        anon_key="test-anon-key",
        transport=httpx.MockTransport(storage),
        timeout=1.0,
    )
    return {
        "web_interface": web,
        "pipeline": pipeline,
        "component": component,
        "agent_tool": agent_tool,
    }, storage, dagster, portainer


def seed_remaining_workspace(repo):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"] = [
        valid_web_interface_asset(workspace_id="production"),
        valid_pipeline_asset(workspace_id="production"),
        valid_component_asset(workspace_id="production"),
        valid_agent_tool_asset(workspace_id="production"),
    ]
    imported = repo.apply_manifest(
        manifest,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "e" * 40,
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


def test_remaining_asset_kinds_plan_apply_noop_and_rollback(repo):
    _imported, workspace_id = seed_remaining_workspace(repo)
    adapters, storage, dagster, portainer = make_remaining_adapters()
    engine, fake_uc, _broker, store, captured = make_engine(
        repo, additional_adapters=adapters
    )
    worker = worker_principal()

    plan_deployment = create_deployment(repo, workspace_id, "plan")
    create_job(repo, plan_deployment, workspace_id)
    planned = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert planned["status"] == "planned"
    plan = repo.get_deployment_plan(plan_deployment["id"])
    assert {step["assetId"] for step in plan["steps"]} == {
        "orders-web-interface",
        "orders-pipeline",
        "orders-component",
        "orders-agent-tool",
    }
    assert {step["operation"] for step in plan["steps"]} == {"create"}
    assert storage.buckets == {}
    assert portainer.containers == {}
    assert fake_uc.tables == {}

    apply_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, apply_deployment, workspace_id, approved_by="approver-user")
    applied = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert applied["status"] == "applied"
    assert len(storage.buckets) == 3
    assert len(portainer.containers) == 2
    actions = repo.list_deployment_actions(apply_deployment["id"])
    assert {action["status"] for action in actions} == {"succeeded"}
    assert {action["executedAs"] for action in actions} == {
        "product-orders-runtime"
    }
    telemetry = json.dumps(captured)
    for adapter_name in (
        "supabase_web",
        "supabase_dagster_pipeline",
        "portainer_component",
        "supabase_agent_tool",
    ):
        assert adapter_name in telemetry
    for secret in (
        "test-service-key",
        "secret-portainer-password",
        "token-product-orders-runtime",
    ):
        assert secret not in json.dumps(store.list_recent())
        assert secret not in telemetry

    rollback_deployment = create_deployment(repo, workspace_id, "rollback")
    create_job(repo, rollback_deployment, workspace_id, approved_by="approver-user")
    rolled_back = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert rolled_back["status"] == "rolled_back"
    assert storage.buckets == {}
    assert portainer.containers == {}
    assert repo.get_deployment(apply_deployment["id"])["status"] == "rolled_back"


def test_remaining_assets_second_apply_is_noop(repo):
    _imported, workspace_id = seed_remaining_workspace(repo)
    adapters, storage, _dagster, portainer = make_remaining_adapters()
    engine, _fake_uc, _broker, _store, _captured = make_engine(
        repo, additional_adapters=adapters
    )
    worker = worker_principal()
    first_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, first_deployment, workspace_id, approved_by="approver-user")
    assert engine.run_next_job(worker_principal=worker, worker_id="worker-1")["status"] == "applied"
    writes = (storage.writes, portainer.writes)
    second_deployment = create_deployment(repo, workspace_id, "apply")
    create_job(repo, second_deployment, workspace_id, approved_by="approver-user")
    second = engine.run_next_job(worker_principal=worker, worker_id="worker-1")
    assert second["status"] == "applied"
    assert (storage.writes, portainer.writes) == writes
    assert {
        step["operation"]
        for step in repo.get_deployment_plan(second_deployment["id"])["steps"]
    } == {"noop"}
