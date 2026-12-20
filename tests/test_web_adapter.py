from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.web import WebInterfaceAdapter
from control_plane.delivery.deployer.planner import desired_web_interface_state
from tests.supabase_fake import FakeSupabaseStorage
from tests.support import valid_web_interface_asset


def make_adapter(fake: FakeSupabaseStorage) -> WebInterfaceAdapter:
    return WebInterfaceAdapter(
        supabase_url="http://supabase.test",
        service_role_key="test-service-key",
        anon_key="test-anon-key",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
    )


def test_web_interface_desired_state_validation_and_visibility():
    asset = valid_web_interface_asset()
    state = desired_web_interface_state(asset)
    assert state["resource"] == "supabase_bucket"
    assert state["bucket"]["name"].startswith("cp-web-")
    assert state["bucket"]["public"] is False
    content = state["object"]["content"]
    assert state["object"]["key"] == "control-plane.json"
    assert content["route"] == "/orders"
    assert content["authProfile"] == "oidc-pkce"
    assert content["framework"] == "static-esm"
    assert content["sourcePath"] == "web/orders"
    assert content["owner"] == "orders-team"
    assert content["contract"] == "CONTRACT-ORDERS-WEB-INTERFACE"
    assert content["servicePrincipal"] == "product-orders-runtime"
    assert desired_web_interface_state(asset) == state

    public = valid_web_interface_asset(
        configuration={
            "route": "/public",
            "authProfile": "public",
            "framework": "react",
        }
    )
    public_state = desired_web_interface_state(public)
    assert public_state["bucket"]["public"] is True
    assert public_state["object"]["content"]["framework"] == "react"

    for bad_config in (
        {"route": "orders", "authProfile": "oidc-pkce"},
        {"route": "/orders", "authProfile": "   "},
        {"route": "/orders", "authProfile": "oidc-pkce", "framework": "vue"},
        {"route": "/orders", "authProfile": "oidc-pkce", "sourcePath": "/abs"},
        {"route": "/orders", "authProfile": "oidc-pkce", "sourcePath": "../secret"},
    ):
        with pytest.raises(ValidationError):
            desired_web_interface_state(
                valid_web_interface_asset(configuration=bad_config)
            )


def test_web_interface_adapter_converges_updates_rollback_delete_and_fails_closed():
    fake = FakeSupabaseStorage()
    adapter = make_adapter(fake)
    asset = valid_web_interface_asset()
    desired = desired_web_interface_state(asset)
    token = "sp-secret-token-value"

    assert adapter.observe(asset, token=token) is None
    assert adapter.converge(desired, None, token=token) == desired
    bucket_name = desired["bucket"]["name"]
    assert fake.buckets[bucket_name]["public"] is False
    assert fake.buckets[bucket_name]["objects"]["control-plane.json"] == (
        desired["object"]["content"]
    )
    assert all(
        req["headers"].get("authorization") == "Bearer test-service-key"
        for req in fake.requests
    )
    assert all(
        req["headers"].get("authorization") != f"Bearer {token}"
        for req in fake.requests
    )
    assert adapter.observe(asset, token=token) == desired
    writes = fake.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert fake.writes == writes

    updated_asset = valid_web_interface_asset(
        name="Orders Web V2",
        configuration={
            "route": "/orders",
            "authProfile": "public",
            "framework": "react",
            "sourcePath": "web/orders-v2",
        },
    )
    updated = desired_web_interface_state(updated_asset)
    assert adapter.converge(updated, desired, token=token) == updated
    assert fake.buckets[bucket_name]["public"] is True
    assert fake.buckets[bucket_name]["objects"]["control-plane.json"]["route"] == "/orders"
    assert fake.buckets[bucket_name]["objects"]["control-plane.json"]["framework"] == "react"
    assert adapter.observe(updated_asset, token=token) == updated
    assert adapter.converge(desired, updated, token=token) == desired
    assert fake.buckets[bucket_name]["public"] is False
    assert adapter.converge(None, desired, token=token) is None
    assert fake.buckets == {}
    assert adapter.observe(asset, token=token) is None

    password = "test-service-key"
    fake.down = True
    with pytest.raises(DomainError) as down_exc:
        adapter.observe(asset, token="sp-token")
    assert down_exc.value.status_code == 503
    assert down_exc.value.code == "adapter_unavailable"
    assert password not in down_exc.value.detail
    fake.down = False
    fake.reject_auth = True
    with pytest.raises(DomainError) as auth_exc:
        adapter.observe(asset, token="sp-token")
    assert auth_exc.value.status_code == 503
    assert auth_exc.value.code == "adapter_unavailable"
