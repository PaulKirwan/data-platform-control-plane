from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.pipeline import PipelineAdapter
from control_plane.delivery.deployer.planner import desired_pipeline_state
from tests.dagster_fake import FakeDagster
from tests.supabase_fake import FakeSupabaseStorage
from tests.support import valid_pipeline_asset


def make_adapter(
    storage: FakeSupabaseStorage, dagster: FakeDagster
) -> PipelineAdapter:
    return PipelineAdapter(
        supabase_url="http://supabase.test",
        service_role_key="test-service-key",
        anon_key="test-anon-key",
        dagster_graphql_url="http://dagster.test/graphql",
        supabase_transport=httpx.MockTransport(storage),
        dagster_transport=httpx.MockTransport(dagster),
        timeout=1.0,
    )


def test_pipeline_desired_state_and_validation():
    asset = valid_pipeline_asset()
    state = desired_pipeline_state(asset)
    assert state["resource"] == "supabase_bucket"
    assert state["bucket"]["name"].startswith("cp-pipe-")
    assert state["bucket"]["public"] is False
    content = state["object"]["content"]
    assert content["orchestrator"] == "dagster"
    assert content["job"] == "reconcile_job"
    assert content["schedule"] == "0 6 * * *"
    assert content["engine"] == "spark"
    assert content["inputs"] == ["platform.bronze.trips"]
    assert content["outputs"] == ["platform.gold.trips"]
    assert content["contract"] == "CONTRACT-ORDERS-PIPELINE"
    assert desired_pipeline_state(asset) == state

    flink = valid_pipeline_asset(
        configuration={
            "orchestrator": "dagster",
            "job": "daily_platform",
            "schedule": "@daily",
            "engine": "flink",
            "inputs": ["b", "a", "a"],
            "outputs": ["z"],
        }
    )
    flink_state = desired_pipeline_state(flink)
    assert flink_state["object"]["content"]["inputs"] == ["a", "b"]
    assert flink_state["object"]["content"]["engine"] == "flink"

    for bad_config in (
        {"orchestrator": "airflow", "job": "reconcile_job", "schedule": "0 6 * * *"},
        {"orchestrator": "dagster", "job": "", "schedule": "0 6 * * *"},
        {"orchestrator": "dagster", "job": "reconcile_job", "schedule": "sometimes"},
        {
            "orchestrator": "dagster",
            "job": "reconcile_job",
            "schedule": "0 6 * * *",
            "engine": "dask",
        },
        {
            "orchestrator": "dagster",
            "job": "reconcile_job",
            "schedule": "0 6 * * *",
            "inputs": "not-a-list",
        },
    ):
        with pytest.raises(ValidationError):
            desired_pipeline_state(valid_pipeline_asset(configuration=bad_config))


def test_pipeline_adapter_validates_dagster_converges_and_rolls_back():
    storage = FakeSupabaseStorage()
    dagster = FakeDagster(["reconcile_job", "daily_platform"])
    adapter = make_adapter(storage, dagster)
    asset = valid_pipeline_asset()
    desired = desired_pipeline_state(asset)
    token = "sp-token"

    assert adapter.observe(asset, token=token) is None
    assert adapter.converge(desired, None, token=token) == desired
    bucket = desired["bucket"]["name"]
    assert storage.buckets[bucket]["objects"]["control-plane.json"]["job"] == "reconcile_job"
    assert any(req["path"] == "/graphql" for req in dagster.requests)
    assert adapter.observe(asset, token=token) == desired
    writes = storage.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert storage.writes == writes

    updated_asset = valid_pipeline_asset(
        name="Orders Pipeline V2",
        configuration={
            "orchestrator": "dagster",
            "job": "daily_platform",
            "schedule": "0 12 * * *",
            "engine": "flink",
            "inputs": ["platform.gold.trips"],
            "outputs": ["platform.exports.trips"],
        },
    )
    updated = desired_pipeline_state(updated_asset)
    assert adapter.converge(updated, desired, token=token) == updated
    assert storage.buckets[bucket]["objects"]["control-plane.json"]["job"] == "daily_platform"
    assert storage.buckets[bucket]["objects"]["control-plane.json"]["engine"] == "flink"
    assert adapter.converge(desired, updated, token=token) == desired
    assert storage.buckets[bucket]["objects"]["control-plane.json"]["job"] == "reconcile_job"
    assert adapter.converge(None, desired, token=token) is None
    assert storage.buckets == {}

    missing_job = valid_pipeline_asset(
        configuration={
            "orchestrator": "dagster",
            "job": "missing_job",
            "schedule": "0 6 * * *",
        }
    )
    with pytest.raises(DomainError) as missing_exc:
        adapter.observe(missing_job, token=token)
    assert missing_exc.value.status_code == 422
    assert missing_exc.value.code == "pipeline_job_not_found"

    dagster.down = True
    with pytest.raises(DomainError) as down_exc:
        adapter.observe(asset, token=token)
    assert down_exc.value.status_code == 503
    assert down_exc.value.code == "adapter_unavailable"
