from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError
from control_plane.delivery.deployer.adapters.database import UnityCatalogAdapter
from control_plane.delivery.deployer.planner import desired_database_state
from tests.support import valid_asset
from tests.uc_fake import FakeUnityCatalog


def make_adapter(fake: FakeUnityCatalog, **kwargs) -> UnityCatalogAdapter:
    return UnityCatalogAdapter(
        base_url="http://uc.test/api/2.1/unity-catalog",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
        **kwargs,
    )


def test_unity_catalog_adapter_uses_iceberg_rest_for_namespaces_tables_updates_and_delete():
    fake = FakeUnityCatalog()
    adapter = make_adapter(fake)
    asset = valid_asset()
    desired = desired_database_state(asset)
    token = "sp-token-orders"
    aliases = {"product-orders-runtime": "dex-sub-product-orders-runtime"}

    assert adapter.observe(asset, token=token, principal_aliases=aliases) is None
    created = adapter.converge(
        desired, None, token=token, principal_aliases=aliases
    )
    assert created == desired
    observed = adapter.observe(asset, token=token, principal_aliases=aliases)
    assert observed == desired
    writes_after_create = fake.writes
    # A second converge against matching observed state is a no-op.
    assert adapter.converge(
        desired, observed, token=token, principal_aliases=aliases
    ) == observed
    assert fake.writes == writes_after_create

    # Table creation goes through Iceberg REST, not UC POST /tables.
    create_paths = [req["path"] for req in fake.requests if req["method"] == "POST"]
    assert any(
        path.endswith("/iceberg/v1/catalogs/unity/namespaces") for path in create_paths
    )
    assert any(
        path.endswith("/iceberg/v1/catalogs/unity/namespaces/orders/tables")
        for path in create_paths
    )
    assert not any(path.endswith("/tables") and "/iceberg/" not in path for path in create_paths)
    permissions_calls = [
        req
        for req in fake.requests
        if "/permissions/table/" in req["path"] and req["method"] == "PATCH"
    ]
    assert permissions_calls[-1]["body"]["changes"][0]["principal"] == (
        "dex-sub-product-orders-runtime"
    )

    updated_desired = {
        **desired,
        "owner": "platform-team",
        "properties": {
            **desired["properties"],
            "control_plane.owner": "platform-team",
            "control_plane.note": "updated",
        },
        "grants": {"product-orders-runtime": ["MODIFY", "SELECT"]},
    }
    updated = adapter.converge(
        updated_desired, observed, token=token, principal_aliases=aliases
    )
    assert updated["owner"] == "platform-team"
    assert adapter.observe(
        asset, token=token, principal_aliases=aliases
    ) == updated_desired
    commit_calls = [
        req
        for req in fake.requests
        if req["method"] == "POST"
        and req["path"].endswith(
            "/iceberg/v1/catalogs/unity/namespaces/orders/tables/orders"
        )
    ]
    assert commit_calls, "expected Iceberg REST table commit update"
    assert not any(
        req["method"] == "PATCH" and req["path"].endswith("/tables/unity.orders.orders")
        for req in fake.requests
    )
    permissions_calls = [
        req
        for req in fake.requests
        if "/permissions/table/" in req["path"] and req["method"] == "PATCH"
    ]
    assert "MODIFY" in permissions_calls[-1]["body"]["changes"][0]["add"]

    restored = adapter.converge(
        desired,
        adapter.observe(asset, token=token, principal_aliases=aliases),
        token=token,
        principal_aliases=aliases,
    )
    assert restored == desired
    removed = adapter.converge(
        None,
        adapter.observe(asset, token=token, principal_aliases=aliases),
        token=token,
        principal_aliases=aliases,
    )
    assert removed is None
    assert adapter.observe(asset, token=token, principal_aliases=aliases) is None
    # Dropping an already-absent table is idempotent.
    assert adapter.converge(None, desired, token=token, principal_aliases=aliases) is None


def test_unity_catalog_adapter_exchanges_token_and_never_uses_sp_token_against_uc():
    fake = FakeUnityCatalog(
        token_exchange_url="http://uc.test/api/1.0/unity-control/auth/tokens",
        exchanged_token="uc-exchanged-token",
        expected_subject_token="dex-sp-token",
    )
    adapter = make_adapter(
        fake,
        token_exchange_url="http://uc.test/api/1.0/unity-control/auth/tokens",
    )
    asset = valid_asset()
    desired = desired_database_state(asset)
    adapter.converge(desired, None, token="dex-sp-token")
    exchange = fake.requests[0]
    assert exchange["path"] == "/api/1.0/unity-control/auth/tokens"
    assert exchange["method"] == "POST"
    assert exchange["form"]["grant_type"] == "urn:ietf:params:oauth:grant-type:token-exchange"
    assert exchange["form"]["subject_token"] == "dex-sp-token"
    assert all(
        req["authorization"] == "Bearer uc-exchanged-token"
        for req in fake.requests[1:]
    )


def test_unity_catalog_adapter_fails_closed_without_leaking_tokens():
    fake = FakeUnityCatalog()
    adapter = make_adapter(fake)
    fake.down = True
    with pytest.raises(DomainError) as exc:
        adapter.observe(valid_asset(), token="sp-secret-token-value")
    assert exc.value.status_code == 503
    assert "sp-secret-token-value" not in exc.value.detail

    exchange_fake = FakeUnityCatalog(
        token_exchange_url="http://uc.test/api/1.0/unity-control/auth/tokens",
        exchange_status=401,
    )
    exchange_adapter = make_adapter(
        exchange_fake,
        token_exchange_url="http://uc.test/api/1.0/unity-control/auth/tokens",
    )
    with pytest.raises(DomainError) as exchange_exc:
        exchange_adapter.observe(valid_asset(), token="sp-secret-token-value")
    assert exchange_exc.value.status_code == 503
    assert "sp-secret-token-value" not in exchange_exc.value.detail
