from __future__ import annotations

import json
from urllib.parse import unquote

import httpx
import pytest

from control_plane.core.errors import DomainError
from control_plane.deployer.adapters.database import UnityCatalogAdapter
from control_plane.deployer.planner import desired_database_state
from tests.support import valid_asset


from tests.uc_fake import FakeUnityCatalog


def make_adapter(fake: FakeUnityCatalog) -> UnityCatalogAdapter:
    return UnityCatalogAdapter(
        base_url="http://uc.test/api/2.1/unity-catalog",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
    )


def test_unity_catalog_adapter_observe_converge_idempotent_update_delete():
    fake = FakeUnityCatalog()
    adapter = make_adapter(fake)
    asset = valid_asset()
    desired = desired_database_state(asset)
    token = "sp-token-orders"

    assert adapter.observe(asset, token=token) is None
    created = adapter.converge(desired, None, token=token)
    assert created == desired
    observed = adapter.observe(asset, token=token)
    assert observed == desired
    writes_after_create = fake.writes
    # A second converge against matching observed state is a no-op.
    assert adapter.converge(desired, observed, token=token) == observed
    assert fake.writes == writes_after_create

    updated_desired = {
        **desired,
        "owner": "platform-team",
        "properties": {**desired["properties"], "control_plane.note": "updated"},
        "grants": {"product-orders-runtime": ["MODIFY", "SELECT"]},
    }
    updated = adapter.converge(updated_desired, observed, token=token)
    assert updated["owner"] == "platform-team"
    assert adapter.observe(asset, token=token) == updated_desired
    permissions_calls = [
        req for req in fake.requests if "/permissions/table/" in req["path"] and req["method"] == "PATCH"
    ]
    assert permissions_calls[-1]["body"]["changes"][0]["principal"] == "product-orders-runtime"
    assert "MODIFY" in permissions_calls[-1]["body"]["changes"][0]["add"]

    restored = adapter.converge(
        desired,
        adapter.observe(asset, token=token),
        token=token,
    )
    assert restored == desired
    removed = adapter.converge(None, adapter.observe(asset, token=token), token=token)
    assert removed is None
    assert adapter.observe(asset, token=token) is None
    # Dropping an already-absent table is idempotent.
    assert adapter.converge(None, desired, token=token) is None


def test_unity_catalog_adapter_fails_closed_without_leaking_token():
    fake = FakeUnityCatalog()
    adapter = make_adapter(fake)
    fake.down = True
    with pytest.raises(DomainError) as exc:
        adapter.observe(valid_asset(), token="sp-secret-token-value")
    assert exc.value.status_code == 503
    assert "sp-secret-token-value" not in exc.value.detail
