from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.agent_tool import AgentToolAdapter
from control_plane.delivery.deployer.planner import desired_agent_tool_state
from tests.supabase_fake import FakeSupabaseStorage
from tests.support import valid_agent_tool_asset


def make_adapter(fake: FakeSupabaseStorage) -> AgentToolAdapter:
    return AgentToolAdapter(
        supabase_url="http://supabase.test",
        service_role_key="test-service-key",
        anon_key="test-anon-key",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
    )


def test_agent_tool_desired_state_and_validation():
    asset = valid_agent_tool_asset()
    state = desired_agent_tool_state(asset)
    assert state["resource"] == "supabase_bucket"
    assert state["bucket"]["name"].startswith("cp-agent-")
    assert state["bucket"]["public"] is False
    content = state["object"]["content"]
    assert content["toolName"] == "orders-query"
    assert content["readOnly"] is True
    assert content["maxRows"] == 1000
    assert content["timeoutSeconds"] == 30
    assert content["allowedTables"] == [
        "platform.gold.trips",
        "platform.kappa.trips",
    ]
    assert content["contract"] == "CONTRACT-ORDERS-AGENT-TOOL"
    assert desired_agent_tool_state(asset) == state

    for bad_config in (
        {
            "toolName": "Bad Tool",
            "readOnly": True,
            "maxRows": 1000,
            "timeoutSeconds": 30,
        },
        {
            "toolName": "orders-query",
            "readOnly": False,
            "maxRows": 1000,
            "timeoutSeconds": 30,
        },
        {
            "toolName": "orders-query",
            "readOnly": True,
            "maxRows": 0,
            "timeoutSeconds": 30,
        },
        {
            "toolName": "orders-query",
            "readOnly": True,
            "maxRows": 1000,
            "timeoutSeconds": 0,
        },
        {
            "toolName": "orders-query",
            "readOnly": True,
            "maxRows": 1000,
            "timeoutSeconds": 30,
            "allowedTables": "platform.gold.trips",
        },
    ):
        with pytest.raises(ValidationError):
            desired_agent_tool_state(
                valid_agent_tool_asset(configuration=bad_config)
            )


def test_agent_tool_adapter_converges_updates_rollback_delete_and_fails_closed():
    fake = FakeSupabaseStorage()
    adapter = make_adapter(fake)
    asset = valid_agent_tool_asset()
    desired = desired_agent_tool_state(asset)
    token = "sp-token"

    assert adapter.observe(asset, token=token) is None
    assert adapter.converge(desired, None, token=token) == desired
    bucket = desired["bucket"]["name"]
    assert fake.buckets[bucket]["public"] is False
    assert fake.buckets[bucket]["objects"]["control-plane.json"]["maxRows"] == 1000
    assert adapter.observe(asset, token=token) == desired
    writes = fake.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert fake.writes == writes

    updated_asset = valid_agent_tool_asset(
        name="Orders Agent Tool V2",
        owner="platform-team",
        configuration={
            "toolName": "orders-query",
            "readOnly": True,
            "maxRows": 500,
            "timeoutSeconds": 15,
            "allowedTables": ["platform.gold.trips"],
        },
    )
    updated = desired_agent_tool_state(updated_asset)
    assert adapter.converge(updated, desired, token=token) == updated
    assert fake.buckets[bucket]["objects"]["control-plane.json"]["maxRows"] == 500
    assert fake.buckets[bucket]["objects"]["control-plane.json"]["owner"] == "platform-team"
    assert adapter.converge(desired, updated, token=token) == desired
    assert fake.buckets[bucket]["objects"]["control-plane.json"]["maxRows"] == 1000
    assert adapter.converge(None, desired, token=token) is None
    assert fake.buckets == {}

    fake.down = True
    with pytest.raises(DomainError) as exc:
        adapter.observe(asset, token=token)
    assert exc.value.status_code == 503
    assert exc.value.code == "adapter_unavailable"
